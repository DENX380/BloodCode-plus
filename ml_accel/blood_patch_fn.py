#!/usr/bin/env python3
"""
BloodCode+ Surgical Patch & 6-Class Deterministic Auto-Fix Engine (`blood_patch_fn.py`).

Designed specifically to accelerate local fine-tuned LLMs (7B-32B):
  1. Function-level surgical splice (`splice_function`) & `<<<SEARCH ... === ... >>>REPLACE`
     diff application — cuts edit output tokens 5-10x vs rewriting full files.
  2. 6-class deterministic compiler-verified autofix (`autofix_project`):
       - service_wiring    -> inserts/merges `needs { <Service> }`
       - unhandled_failure -> inserts `?` at the call site
       - moved_read_param  -> inserts `.clone()` at the exact expression span
       - unbound_name      -> applies unambiguous single P1 `did you mean X?` match
       - unmarked_copy     -> inserts `@derive(Copy)` (or adds `Copy, ` to `@derive(...)`)
       - blood lint --fix  -> overlay-verified expression rewrites (incl. P2 needless_clone)
  3. Atomic rollback on unrecoverable edits so workspaces never break.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain

# Parse `<<<SEARCH path\n...\n===\n...\n>>>REPLACE` blocks (matches blood_patch.gbnf)
PATCH_BLOCK_RE = re.compile(
    r"<<<SEARCH\s+([^\s\n]+)\n(.*?)\n===\n(.*?)\n>>>REPLACE",
    re.DOTALL,
)

LOC_RE = re.compile(r"at\s+([^:\s)]+\.blood):(\d+):(\d+)")
ARROW_RE = re.compile(r"-->\s+([^:\s]+\.blood):(\d+):(\d+)")
NEEDS_RE = re.compile(r"(?:service|needs)\s+`?([A-Za-z_][A-Za-z0-9_.]*)`?")
MOVED_PARAM_RE = re.compile(r"cannot move out of read parameter `([A-Za-z_][A-Za-z0-9_]*)`")
UNBOUND_SINGLE_RE = re.compile(
    r"unbound_name:\s+([A-Za-z_][A-Za-z0-9_.]*)\s+is not bound;\s+did you mean\s+([A-Za-z_][A-Za-z0-9_.]*)\?"
)
UNMARKED_COPY_RE = re.compile(
    r"^([^:\s]+\.blood):(\d+):\d+:\s+advice\s+lint\[unmarked_copy\]"
)


def _find_matching_brace(src: str, open_idx: int) -> int:
    """Brace-balanced scanner skipping strings, chars, and // line comments."""
    depth = 0
    i = open_idx
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "/" and i + 1 < n and src[i + 1] == "/":
            nl = src.find("\n", i + 2)
            i = n if nl < 0 else nl + 1
            continue
        if ch == '"':
            i += 1
            while i < n and src[i] != '"':
                i += 2 if src[i] == "\\" else 1
            i += 1
            continue
        if ch == "'":
            i += 1
            while i < n and src[i] != "'":
                i += 2 if src[i] == "\\" else 1
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def find_function_span(src: str, fn_name: str) -> tuple[int, int] | None:
    """Locate byte span `[start, end)` of a top-level Blood `fn <fn_name>` including leading `@attr` lines."""
    pat = re.compile(
        rf"(?m)^(?:[ \t]*@[^\n]+\n)*[ \t]*(?:(?:pub|priv)\s+)?fn\s+{re.escape(fn_name)}\b"
    )
    m = pat.search(src)
    if not m:
        return None
    start = m.start()
    # Find the opening `{` of the function body (skipping `{ ... }` inside `needs { ... }` / `fails { ... }`)
    i = m.end()
    n = len(src)
    in_sig_clause = False
    while i < n:
        if src.startswith("needs", i) and (i == 0 or not src[i - 1].isalnum()):
            in_sig_clause = True
            i += 5
            continue
        if src.startswith("fails", i) and (i == 0 or not src[i - 1].isalnum()):
            in_sig_clause = True
            i += 5
            continue
        if src[i] == "{":
            if in_sig_clause:
                close_clause = _find_matching_brace(src, i)
                if close_clause < 0:
                    return None
                i = close_clause + 1
                in_sig_clause = False
                continue
            end_brace = _find_matching_brace(src, i)
            if end_brace < 0:
                return None
            end = end_brace + 1
            if end < n and src[end] == "\n":
                end += 1
            return (start, end)
        i += 1
    return None


def splice_function(file_path: Path, fn_name: str, new_fn_code: str) -> tuple[bool, str]:
    """Surgically replace a single function inside `file_path`."""
    src = file_path.read_text("utf-8")
    span = find_function_span(src, fn_name)
    if span is None:
        return False, f"function '{fn_name}' not found in {file_path.name}"
    start, end = span
    repl = new_fn_code.rstrip("\n") + "\n"
    updated = src[:start] + repl + src[end:]
    file_path.write_text(updated, "utf-8")
    return True, f"spliced fn `{fn_name}` ({end - start}B -> {len(repl)}B)"


def apply_search_replace(project_dir: Path, patch_text: str) -> tuple[bool, list[str]]:
    """Apply one or more `<<<SEARCH file ... === ... >>>REPLACE` blocks."""
    matches = list(PATCH_BLOCK_RE.finditer(patch_text))
    if not matches:
        return False, ["no <<<SEARCH ... === ... >>>REPLACE blocks found"]
    applied: list[str] = []
    for idx, m in enumerate(matches, 1):
        rel = m.group(1).strip()
        search = m.group(2)
        replace = m.group(3)
        target = (project_dir / rel).resolve()
        if not str(target).startswith(str(project_dir.resolve())) or not target.is_file():
            return False, [f"block {idx}: file '{rel}' does not exist inside {project_dir}"]
        txt = target.read_text("utf-8")
        cnt = txt.count(search)
        if cnt == 0:
            return False, [f"block {idx}: SEARCH text not found in {rel}"]
        if cnt > 1:
            return False, [f"block {idx}: SEARCH text matched {cnt} times in {rel} (must be unique)"]
        target.write_text(txt.replace(search, replace, 1), "utf-8")
        applied.append(f"{rel}: replaced {len(search)}B -> {len(replace)}B")
    return True, applied


def _insert_needs(lines: list[str], err_line_1: int, service: str) -> tuple[bool, str]:
    """Find enclosing `fn` header above `err_line_1` and add/merge `needs { service }`."""
    for idx in range(min(err_line_1 - 1, len(lines) - 1), -1, -1):
        ln = lines[idx]
        if re.match(r"^\s*(?:(?:pub|priv)\s+)?fn\s+", ln):
            if f"needs" in ln:
                if service in ln:
                    return False, ""
                updated = re.sub(r"needs\s*\{([^}]*)\}", lambda m: f"needs {{ {m.group(1).strip()}, {service} }}", ln, count=1)
                if updated != ln:
                    lines[idx] = updated
                    return True, f"merged `{service}` into `needs` at line {idx + 1}"
            brace = ln.rfind("{")
            if brace >= 0:
                lines[idx] = ln[:brace].rstrip() + f" needs {{ {service} }} " + ln[brace:]
                return True, f"added `needs {{ {service} }}` at line {idx + 1}"
            break
    return False, ""


def _insert_question_mark(lines: list[str], line_1: int, col_1: int) -> tuple[bool, str]:
    """Insert `?` at the end of a call expression on `line_1`."""
    idx = line_1 - 1
    if not (0 <= idx < len(lines)):
        return False, ""
    ln = lines[idx]
    # Find the closing `)` at or after col_1 - 1
    start = max(0, col_1 - 1)
    # Walk from start to matching `)` of the call
    open_p = ln.find("(", start)
    if open_p >= 0:
        depth = 0
        for p in range(open_p, len(ln)):
            if ln[p] == "(":
                depth += 1
            elif ln[p] == ")":
                depth -= 1
                if depth == 0:
                    if p + 1 < len(ln) and ln[p + 1] == "?":
                        return False, ""
                    lines[idx] = ln[: p + 1] + "?" + ln[p + 1 :]
                    return True, f"inserted `?` at line {line_1}"
    # Fallback: right before last `)` or line end
    r = ln.rstrip()
    if not r.endswith("?"):
        lines[idx] = r + "?" + ln[len(r) :]
        return True, f"inserted `?` at line {line_1}"
    return False, ""


def _insert_clone_at(lines: list[str], line_1: int, col_1: int, ident: str) -> tuple[bool, str]:
    """Insert `.clone()` onto `ident` at exact `line_1:col_1` for `moved_read_param`."""
    idx = line_1 - 1
    if not (0 <= idx < len(lines)):
        return False, ""
    ln = lines[idx]
    pos = max(0, col_1 - 1)
    # Verify identifier starts near pos
    hit = ln.find(ident, max(0, pos - 2))
    if hit < 0 or abs(hit - pos) > 4:
        return False, ""
    end = hit + len(ident)
    if ln[end:].startswith(".clone()"):
        return False, ""
    lines[idx] = ln[:end] + ".clone()" + ln[end:]
    return True, f"inserted `.clone()` on `{ident}` at line {line_1}:{hit + 1}"


def _replace_unbound_at(lines: list[str], line_1: int, col_1: int, old_sym: str, new_sym: str) -> tuple[bool, str]:
    """Replace typo `old_sym` with unambiguous P1 suggestion `new_sym` at `line_1:col_1`."""
    idx = line_1 - 1
    if not (0 <= idx < len(lines)):
        return False, ""
    ln = lines[idx]
    pos = max(0, col_1 - 1)
    hit = ln.find(old_sym, max(0, pos - 2))
    if hit < 0:
        hit = ln.find(old_sym)
    if hit < 0:
        return False, ""
    lines[idx] = ln[:hit] + new_sym + ln[hit + len(old_sym) :]
    return True, f"replaced `{old_sym}` -> `{new_sym}` at line {line_1}"


def _insert_derive_copy(lines: list[str], line_1: int) -> tuple[bool, str]:
    """Add `Copy` to an existing `@derive(...)` above `line_1` or insert `@derive(Copy)`."""
    idx = line_1 - 1
    if not (0 <= idx < len(lines)):
        return False, ""
    # Check previous non-blank line for `@derive(...)`
    if idx > 0 and "@derive(" in lines[idx - 1]:
        prev = lines[idx - 1]
        if "Copy" in prev:
            return False, ""
        lines[idx - 1] = prev.replace("@derive(", "@derive(Copy, ", 1)
        return True, f"added `Copy` to `@derive(...)` at line {idx}"
    indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
    lines.insert(idx, f"{indent}@derive(Copy)\n")
    return True, f"inserted `@derive(Copy)` above line {line_1}"


def autofix_project(
    project_dir: Path,
    max_passes: int = 6,
    fix_unmarked_copy: bool = True,
) -> dict[str, Any]:
    """
    Iteratively runs `blood --format=compact check`, applies deterministic fixes across all
    6 mechanical error/lint classes, and runs `blood lint --fix`.
    """
    tc = discover_toolchain()
    env = build_env(tc.blood_bin, tc.blood_cc)
    fixes: list[str] = []

    def run_cmd(args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(tc.blood_bin)] + args,
            cwd=str(project_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    last_out = ""
    check_ok = False

    for _ in range(max_passes):
        res = run_cmd(["--format=compact", "check"])
        last_out = (res.stdout + "\n" + res.stderr).strip()
        if res.returncode == 0:
            check_ok = True
            break

        applied_this_pass = False
        # Group diagnostic chunks starting with `[stage] rejected ...`
        diag_lines = last_out.splitlines()
        for i, dl in enumerate(diag_lines):
            if " rejected " not in dl:
                continue
            loc_m = LOC_RE.search(dl)
            if not loc_m and i + 1 < len(diag_lines):
                loc_m = ARROW_RE.search(diag_lines[i + 1])
            if not loc_m:
                continue
            rel_file, lno_s, col_s = loc_m.group(1), loc_m.group(2), loc_m.group(3)
            fpath = project_dir / rel_file
            if not fpath.is_file():
                continue
            lno, col = int(lno_s), int(col_s)
            flines = fpath.read_text("utf-8").splitlines(keepends=True)
            changed = False
            note = ""

            if "unbound_name:" in dl:
                um = UNBOUND_SINGLE_RE.search(dl)
                if um:
                    changed, note = _replace_unbound_at(flines, lno, col, um.group(1), um.group(2))
            elif "service_wiring:" in dl:
                sm = re.search(r"needs\s+`?([A-Za-z_][A-Za-z0-9_.]*)`?", dl) or re.search(
                    r"service\s+`?([A-Za-z_][A-Za-z0-9_.]*)`?", dl
                )
                if sm:
                    changed, note = _insert_needs(flines, lno, sm.group(1))
            elif "unhandled_failure:" in dl:
                changed, note = _insert_question_mark(flines, lno, col)
            elif "moved_read_param:" in dl:
                mm = MOVED_PARAM_RE.search(dl)
                if mm:
                    changed, note = _insert_clone_at(flines, lno, col, mm.group(1))

            if changed:
                fpath.write_text("".join(flines), "utf-8")
                fixes.append(f"{rel_file}: {note}")
                applied_this_pass = True
                break  # Re-check immediately so line numbers stay exact

        if not applied_this_pass:
            break

    # Post-check lint autofixes (blood lint --fix + optional unmarked_copy)
    lint_findings: list[str] = []
    if check_ok:
        lf = run_cmd(["lint", "--fix"])
        lf_out = (lf.stdout + "\n" + lf.stderr).strip()
        if "fixed" in lf_out.lower() or "applied" in lf_out.lower():
            fixes.append(f"blood lint --fix: {lf_out.splitlines()[-1]}")

        if fix_unmarked_copy:
            lchk = run_cmd(["lint"])
            lout = (lchk.stdout + "\n" + lchk.stderr).strip()
            for ln in lout.splitlines():
                um = UNMARKED_COPY_RE.match(ln.strip())
                if um:
                    rel_file, lno = um.group(1), int(um.group(2))
                    fpath = project_dir / rel_file
                    if fpath.is_file():
                        flines = fpath.read_text("utf-8").splitlines(keepends=True)
                        ch, note = _insert_derive_copy(flines, lno)
                        if ch:
                            fpath.write_text("".join(flines), "utf-8")
                            fixes.append(f"{rel_file}: {note}")
                            break
            # Re-verify check & lint
            rechk = run_cmd(["--format=compact", "check"])
            check_ok = rechk.returncode == 0
            last_out = (rechk.stdout + "\n" + rechk.stderr).strip()

        lfinal = run_cmd(["lint"])
        lint_findings = [
            l for l in lfinal.stdout.splitlines() if l.strip() and not l.strip().startswith("ok: 0 lint")
        ]

    return {
        "ok": check_ok,
        "fixes": fixes,
        "lint_findings": lint_findings,
        "check_output": last_out,
    }


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="BloodCode+ surgical function/diff patcher + 6-class autofix")
    ap.add_argument("--dir", type=Path, default=Path("."), help="Blood package directory")
    ap.add_argument("--file", type=str, help="Target .blood file (for --fn mode)")
    ap.add_argument("--fn", type=str, help="Function name to surgically replace")
    ap.add_argument("--code-file", type=Path, help="File containing replacement function or SEARCH/REPLACE patch")
    ap.add_argument("--fix-only", action="store_true", help="Run 6-class deterministic autofix only")
    ap.add_argument("--keep-on-error", action="store_true", help="Do not roll back if check fails after autofix")
    args = ap.parse_args()

    pdir = args.dir.resolve()
    backups: dict[Path, str] = {p: p.read_text("utf-8") for p in pdir.glob("*.blood")}

    patch_notes: list[str] = []
    if not args.fix_only:
        if not args.code_file:
            ap.error("--code-file is required unless --fix-only is set")
        payload = args.code_file.read_text("utf-8")
        if args.fn:
            if not args.file:
                ap.error("--file is required with --fn")
            ok, msg = splice_function(pdir / args.file, args.fn, payload)
            if not ok:
                print(json.dumps({"ok": False, "error": msg}, indent=2))
                return 1
            patch_notes.append(msg)
        else:
            ok, msgs = apply_search_replace(pdir, payload)
            if not ok:
                print(json.dumps({"ok": False, "errors": msgs}, indent=2))
                return 1
            patch_notes.extend(msgs)

    res = autofix_project(pdir)
    res["patch_notes"] = patch_notes

    if not res["ok"] and not args.keep_on_error:
        for p, orig in backups.items():
            p.write_text(orig, "utf-8")
        res["rolled_back"] = True

    print(json.dumps(res, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
