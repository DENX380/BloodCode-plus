#!/usr/bin/env python3
"""
blood-agent-mcp: Version-agnostic MCP server & CLI harness for the Blood programming language.

Dynamically reads SKILL.md, std.sig, pkg.sig, and migrations/api-diff.txt from whichever
Blood toolchain is currently active — zero code changes required across Blood upgrades.

Usage:
  MCP stdio server:  python3 blood_agent_mcp.py
  CLI direct call:   python3 blood_agent_mcp.py --cli <tool_name> '<json_args>'
"""

from __future__ import annotations

import difflib
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Toolchain auto-discovery (100% version-agnostic)
# ---------------------------------------------------------------------------

FALLBACK_BLOOD_HOMES = [
    Path.home() / ".blood-code-plus",
    Path.home() / ".blood",
]

FALLBACK_CLANGS: list[Path] = []


@dataclass
class ToolchainInfo:
    blood_bin: Path
    real_dir: Path
    share_dir: Path
    blood_cc: str | None
    version: str


def discover_toolchain() -> ToolchainInfo:
    blood_bin: Path | None = None
    env_home = os.environ.get("BLOOD_HOME")
    if env_home:
        cand = Path(env_home) / "bin" / "blood"
        if cand.is_file() and os.access(cand, os.X_OK):
            blood_bin = cand

    if blood_bin is None:
        in_path = shutil.which("blood")
        if in_path:
            blood_bin = Path(in_path)

    if blood_bin is None:
        for h in FALLBACK_BLOOD_HOMES:
            cand = h / "bin" / "blood"
            if cand.is_file() and os.access(cand, os.X_OK):
                blood_bin = cand
                break

    if blood_bin is None:
        raise RuntimeError(
            "blood binary not found. Set BLOOD_HOME or add ~/.blood/bin to PATH."
        )

    real_bin = Path(os.path.realpath(blood_bin))
    real_dir = real_bin.parent
    share_dir = real_dir / "share"

    blood_cc = os.environ.get("BLOOD_CC")
    if not blood_cc:
        sys_clang = shutil.which("clang")
        if sys_clang:
            blood_cc = sys_clang
        else:
            for c in FALLBACK_CLANGS:
                if c.is_file() and os.access(c, os.X_OK):
                    blood_cc = str(c)
                    break

    env = build_env(blood_bin, blood_cc)
    ver_out = subprocess.run(
        [str(blood_bin), "--version"],
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )
    version = ver_out.stdout.strip() or "unknown"
    return ToolchainInfo(
        blood_bin=blood_bin,
        real_dir=real_dir,
        share_dir=share_dir,
        blood_cc=blood_cc,
        version=version,
    )


def build_env(blood_bin: Path, blood_cc: str | None) -> dict[str, str]:
    env = os.environ.copy()
    bin_dir = str(blood_bin.parent)
    if bin_dir not in env.get("PATH", "").split(":"):
        env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
    if blood_cc:
        env["BLOOD_CC"] = blood_cc
    # Infer BLOOD_HOME if blood_bin is <home>/bin/blood
    if blood_bin.parent.name == "bin":
        env.setdefault("BLOOD_HOME", str(blood_bin.parent.parent))
    return env


# ---------------------------------------------------------------------------
# Signature index for std.sig + pkg.sig (27k+ symbols, ~15ms load)
# ---------------------------------------------------------------------------

SIG_LINE_RE = re.compile(
    r"^(?:pub\s+)?(?P<kind>fn|struct|enum|trait|type|const|service|layer|impl)\s+"
    r"(?P<sym>[A-Za-z_][A-Za-z0-9_.]*)"
)


@dataclass(slots=True)
class SigEntry:
    kind: str
    symbol: str
    namespace: str
    leaf: str
    line: str
    source: str  # "std" | "pkg" | "workspace"


class SignatureIndex:
    def __init__(self) -> None:
        self._loaded_dir: Path | None = None
        self.entries: list[SigEntry] = []
        self.by_symbol: dict[str, list[SigEntry]] = {}
        self.by_namespace: dict[str, list[SigEntry]] = {}
        self.by_leaf_lower: dict[str, list[SigEntry]] = {}

    def ensure_loaded(self, share_dir: Path) -> None:
        if self._loaded_dir == share_dir and self.entries:
            return
        self.entries.clear()
        self.by_symbol.clear()
        self.by_namespace.clear()
        self.by_leaf_lower.clear()

        skill_dir = share_dir / "skill"
        for src, fname in (("std", "std.sig"), ("pkg", "pkg.sig")):
            p = skill_dir / fname
            if not p.is_file():
                continue
            with p.open("r", encoding="utf-8", errors="replace") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#"):
                        continue
                    m = SIG_LINE_RE.match(line)
                    if not m:
                        continue
                    kind = m.group("kind")
                    sym = m.group("sym")
                    if "." in sym:
                        ns, leaf = sym.rsplit(".", 1)
                    else:
                        ns, leaf = "", sym
                    entry = SigEntry(kind, sym, ns, leaf, line, src)
                    self.entries.append(entry)
                    self.by_symbol.setdefault(sym, []).append(entry)
                    self.by_namespace.setdefault(ns, []).append(entry)
                    self.by_leaf_lower.setdefault(leaf.lower(), []).append(entry)
        self._loaded_dir = share_dir

    def search(
        self,
        query: str,
        scope: str = "all",
        limit: int = 15,
        extra_entries: list[SigEntry] | None = None,
    ) -> list[dict[str, Any]]:
        q = query.strip()
        if not q:
            return []
        q_low = q.lower()
        is_glob = any(ch in q for ch in ("*", "?", "["))
        q_ns, q_leaf = (q.rsplit(".", 1) if "." in q else ("", q))
        q_ns_low = q_ns.lower()
        q_leaf_low = q_leaf.lower()
        tokens = [t for t in re.split(r"[\s._:]+", q_low) if t]

        pool = self.entries if not extra_entries else (extra_entries + self.entries)
        scored: list[tuple[float, SigEntry]] = []

        for e in pool:
            if scope == "std" and e.source != "std":
                continue
            if scope == "pkg" and e.source != "pkg":
                continue

            sym_low = e.symbol.lower()
            ns_low = e.namespace.lower()
            leaf_low = e.leaf.lower()
            score = 0.0

            if is_glob:
                if fnmatch.fnmatch(sym_low, q_low) or fnmatch.fnmatch(e.line.lower(), q_low):
                    score = 0.90 if fnmatch.fnmatch(sym_low, q_low) else 0.70
            else:
                if sym_low == q_low:
                    score = 1.00
                elif q_ns and ns_low == q_ns_low:
                    # Exact namespace match — huge boost for typo fixing (std.time.secs -> std.time.seconds)
                    if leaf_low.startswith(q_leaf_low) or q_leaf_low.startswith(leaf_low):
                        ratio = difflib.SequenceMatcher(None, q_leaf_low, leaf_low).ratio()
                        score = 0.85 + 0.14 * ratio
                    else:
                        ratio = difflib.SequenceMatcher(None, q_leaf_low, leaf_low).ratio()
                        if ratio >= 0.45:
                            score = 0.65 + 0.25 * ratio
                elif q_low in sym_low:
                    score = 0.78 + 0.10 * (len(q_low) / max(len(sym_low), 1))
                elif tokens and all(t in sym_low for t in tokens):
                    score = 0.72 + 0.08 * (sum(len(t) for t in tokens) / max(len(sym_low), 1))
                elif q_low in e.line.lower():
                    score = 0.55
                else:
                    # Fuzzy fallback on leaf or full symbol
                    if q_ns and (q_ns_low in ns_low or ns_low in q_ns_low):
                        ratio = difflib.SequenceMatcher(None, q_leaf_low, leaf_low).ratio()
                        if ratio >= 0.55:
                            score = 0.50 + 0.30 * ratio
                    elif not q_ns and abs(len(leaf_low) - len(q_leaf_low)) <= 5:
                        ratio = difflib.SequenceMatcher(None, q_leaf_low, leaf_low).ratio()
                        if ratio >= 0.72:
                            score = 0.45 + 0.30 * ratio

            if score > 0.0:
                # Prefer std slightly over pkg on ties; workspace highest
                if e.source == "workspace":
                    score += 0.03
                elif e.source == "std":
                    score += 0.01
                scored.append((score, e))

        scored.sort(key=lambda x: (-x[0], len(x[1].symbol), x[1].symbol))
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for sc, e in scored:
            if e.line in seen:
                continue
            seen.add(e.line)
            out.append(
                {
                    "score": round(min(sc, 1.0), 3),
                    "source": e.source,
                    "symbol": e.symbol,
                    "signature": e.line,
                }
            )
            if len(out) >= limit:
                break
        return out


INDEX = SignatureIndex()


# ---------------------------------------------------------------------------
# Helpers for running Blood commands & parsing diagnostics
# ---------------------------------------------------------------------------

DIAG_HEADER_RE = re.compile(
    r"^\[(?P<stage>[^\]]+)\]\s+rejected\s+(?P<code>[a-z0-9_]+):\s+(?P<msg>.+?)"
    r"(?:\s+at\s+(?P<file>[^\s:]+):(?P<line>\d+):(?P<col>\d+)(?:\s+\([^)]*\))?)?$"
)
ARROW_LOC_RE = re.compile(r"^\s*-->\s+(?P<file>[^\s:]+):(?P<line>\d+):(?P<col>\d+)", re.MULTILINE)
UNBOUND_SYM_RE = re.compile(r"rejected\s+unbound_name:\s+([A-Za-z_][A-Za-z0-9_.]*)")
DOT_CALL_RE = re.compile(r"rejected\s+dot_call:.*?[`']([A-Za-z_][A-Za-z0-9_]*)[`']")
NEEDS_MISSING_RE = re.compile(r"this call needs\s+`([^`]+)`")
MOVED_PARAM_RE = re.compile(r"cannot move out of read parameter `([A-Za-z_][A-Za-z0-9_]*)`")
UNBOUND_SINGLE_RE = re.compile(
    r"unbound_name:\s+([A-Za-z_][A-Za-z0-9_.]*)\s+is not bound;\s+did you mean\s+([A-Za-z_][A-Za-z0-9_.]*)\?"
)
UNMARKED_COPY_RE = re.compile(
    r"^([^:\s]+\.blood):(\d+):\d+:\s+advice\s+lint\[unmarked_copy\]"
)
PATCH_BLOCK_RE = re.compile(
    r"<<<SEARCH\s+([^\s\n]+)\n(.*?)\n===\n(.*?)\n>>>REPLACE",
    re.DOTALL,
)
HINT_RE = re.compile(r"^\s*hint:\s*(.+)$", re.MULTILINE)


def run_blood(
    tc: ToolchainInfo,
    args: list[str],
    cwd: Path,
    timeout: int = 60,
) -> tuple[int, str, str, float]:
    env = build_env(tc.blood_bin, tc.blood_cc)
    t0 = time.perf_counter()
    res = subprocess.run(
        [str(tc.blood_bin)] + args,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    dt_ms = (time.perf_counter() - t0) * 1000.0
    return res.returncode, res.stdout, res.stderr, dt_ms


def workspace_sig_entries(tc: ToolchainInfo, project_dir: Path) -> list[SigEntry]:
    rc, out, _, _ = run_blood(tc, ["map", "--sig"], project_dir, timeout=20)
    if rc != 0:
        return []
    entries: list[SigEntry] = []
    for raw in out.splitlines():
        line = raw.strip()
        m = SIG_LINE_RE.match(line)
        if not m:
            continue
        kind = m.group("kind")
        sym = m.group("sym")
        ns, leaf = (sym.rsplit(".", 1) if "." in sym else ("", sym))
        entries.append(SigEntry(kind, sym, ns, leaf, line, "workspace"))
    return entries


def parse_diagnostic(raw: str) -> dict[str, Any]:
    first_line = raw.splitlines()[0].strip() if raw else ""
    m = DIAG_HEADER_RE.match(first_line)
    loc_m = ARROW_LOC_RE.search(raw)
    hint_m = HINT_RE.search(raw)
    fname = (m.group("file") if (m and m.group("file")) else None) or (loc_m.group("file") if loc_m else None)
    line_s = (m.group("line") if (m and m.group("line")) else None) or (loc_m.group("line") if loc_m else None)
    col_s = (m.group("col") if (m and m.group("col")) else None) or (loc_m.group("col") if loc_m else None)
    d: dict[str, Any] = {
        "stage": m.group("stage") if m else "unknown",
        "code": m.group("code") if m else "error",
        "message": m.group("msg").strip() if m else first_line,
        "file": fname,
        "line": int(line_s) if line_s else None,
        "col": int(col_s) if col_s else None,
        "hint": hint_m.group(1).strip() if hint_m else None,
    }
    return d


def try_safe_autofix_unhandled_failure(
    tc: ToolchainInfo, project_dir: Path, diag: dict[str, Any]
) -> str | None:
    """Append '?' to a failing expression on diag['line'] if it reduces error count."""
    fname, line_no = diag.get("file"), diag.get("line")
    if not fname or not line_no:
        return None
    fpath = project_dir / fname
    if not fpath.is_file():
        return None
    orig_text = fpath.read_text(encoding="utf-8")
    lines = orig_text.splitlines(keepends=True)
    idx = line_no - 1
    if idx < 0 or idx >= len(lines):
        return None
    line = lines[idx]
    stripped = line.rstrip("\r\n")
    nl = line[len(stripped):]
    # Insert '?' after the call's closing ')' if not already followed by '?'
    m = re.search(r"(\))(\s*(?:\{|//.*)?)$", stripped)
    if not m or stripped[: m.start(1) + 1].endswith(")?"):
        return None
    new_line = stripped[: m.end(1)] + "?" + stripped[m.end(1):] + nl
    lines[idx] = new_line
    fpath.write_text("".join(lines), encoding="utf-8")
    return f"inserted '?' at {fname}:{line_no}"


def try_safe_autofix_service_wiring(
    tc: ToolchainInfo, project_dir: Path, diag: dict[str, Any], raw_diag: str
) -> str | None:
    """Add missing service to enclosing fn's `needs { ... }` clause."""
    m_need = NEEDS_MISSING_RE.search(raw_diag)
    fname, line_no = diag.get("file"), diag.get("line")
    if not m_need or not fname or not line_no:
        return None
    needed_svc = m_need.group(1)
    fpath = project_dir / fname
    if not fpath.is_file():
        return None
    orig_text = fpath.read_text(encoding="utf-8")
    lines = orig_text.splitlines(keepends=True)
    # Walk backwards to find enclosing `fn ` declaration
    fn_idx = None
    for i in range(min(line_no - 1, len(lines) - 1), -1, -1):
        if re.match(r"^\s*(?:pub\s+|priv\s+)?fn\s+", lines[i]):
            fn_idx = i
            break
    if fn_idx is None:
        return None
    fn_line = lines[fn_idx]
    if needed_svc in fn_line:
        return None
    if "needs {" in fn_line:
        new_line = fn_line.replace("needs {", f"needs {{ {needed_svc},", 1)
    elif " fails {" in fn_line:
        new_line = fn_line.replace(" fails {", f" needs {{ {needed_svc} }} fails {{", 1)
    elif "{" in fn_line:
        brace_pos = fn_line.rfind("{")
        new_line = fn_line[:brace_pos].rstrip() + f" needs {{ {needed_svc} }} " + fn_line[brace_pos:]
    else:
        return None
    lines[fn_idx] = new_line
    fpath.write_text("".join(lines), encoding="utf-8")
    return f"added `needs {{ {needed_svc} }}` at {fname}:{fn_idx + 1}"


def try_safe_autofix_moved_read_param(
    project_dir: Path, diag: dict[str, Any], raw_diag: str
) -> str | None:
    """Insert `.clone()` on a read-borrowed parameter at exact diag line:col."""
    m = MOVED_PARAM_RE.search(raw_diag)
    fname, line_no, col_no = diag.get("file"), diag.get("line"), diag.get("col")
    if not m or not fname or not line_no or not col_no:
        return None
    ident = m.group(1)
    fpath = project_dir / fname
    if not fpath.is_file():
        return None
    lines = fpath.read_text(encoding="utf-8").splitlines(keepends=True)
    idx = line_no - 1
    if not (0 <= idx < len(lines)):
        return None
    ln = lines[idx]
    pos = max(0, col_no - 1)
    hit = ln.find(ident, max(0, pos - 2))
    if hit < 0 or abs(hit - pos) > 4:
        return None
    end = hit + len(ident)
    if ln[end:].startswith(".clone()"):
        return None
    lines[idx] = ln[:end] + ".clone()" + ln[end:]
    fpath.write_text("".join(lines), encoding="utf-8")
    return f"inserted `.clone()` on `{ident}` at {fname}:{line_no}:{hit + 1}"


def try_safe_autofix_unbound_single(
    project_dir: Path, diag: dict[str, Any], raw_diag: str
) -> str | None:
    """Apply unambiguous single P1 `did you mean X?` match at diag line:col."""
    m = UNBOUND_SINGLE_RE.search(raw_diag)
    fname, line_no, col_no = diag.get("file"), diag.get("line"), diag.get("col")
    if not m or not fname or not line_no:
        return None
    old_sym, new_sym = m.group(1), m.group(2)
    fpath = project_dir / fname
    if not fpath.is_file():
        return None
    lines = fpath.read_text(encoding="utf-8").splitlines(keepends=True)
    idx = line_no - 1
    if not (0 <= idx < len(lines)):
        return None
    ln = lines[idx]
    pos = max(0, (col_no or 1) - 1)
    hit = ln.find(old_sym, max(0, pos - 2))
    if hit < 0:
        hit = ln.find(old_sym)
    if hit < 0:
        return None
    lines[idx] = ln[:hit] + new_sym + ln[hit + len(old_sym) :]
    fpath.write_text("".join(lines), encoding="utf-8")
    return f"replaced `{old_sym}` -> `{new_sym}` at {fname}:{line_no}"


def try_safe_autofix_unmarked_copy(tc: ToolchainInfo, project_dir: Path) -> list[str]:
    """Insert `@derive(Copy)` (or add `Copy` to `@derive(...)`) for `lint[unmarked_copy]`."""
    applied: list[str] = []
    for _ in range(4):
        rc_l, out_l, err_l, _ = run_blood(tc, ["lint"], project_dir, timeout=30)
        if rc_l != 0 and not out_l:
            break
        hit_any = False
        for raw_ln in (out_l + "\n" + err_l).splitlines():
            m = UNMARKED_COPY_RE.match(raw_ln.strip())
            if not m:
                continue
            fname, line_no = m.group(1), int(m.group(2))
            fpath = project_dir / fname
            if not fpath.is_file():
                continue
            lines = fpath.read_text(encoding="utf-8").splitlines(keepends=True)
            idx = line_no - 1
            if not (0 <= idx < len(lines)):
                continue
            if idx > 0 and "@derive(" in lines[idx - 1]:
                if "Copy" in lines[idx - 1]:
                    continue
                lines[idx - 1] = lines[idx - 1].replace("@derive(", "@derive(Copy, ", 1)
                note = f"added `Copy` to `@derive(...)` at {fname}:{idx}"
            else:
                indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
                lines.insert(idx, f"{indent}@derive(Copy)\n")
                note = f"inserted `@derive(Copy)` above {fname}:{line_no}"
            fpath.write_text("".join(lines), encoding="utf-8")
            applied.append(note)
            hit_any = True
            break
        if not hit_any:
            break
    return applied


def _find_matching_brace(src: str, open_idx: int) -> int:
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


def _find_function_span(src: str, fn_name: str) -> tuple[int, int] | None:
    pat = re.compile(
        rf"(?m)^(?:[ \t]*@[^\n]+\n)*[ \t]*(?:(?:pub|priv)\s+)?fn\s+{re.escape(fn_name)}\b"
    )
    m = pat.search(src)
    if not m:
        return None
    start = m.start()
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
                close_c = _find_matching_brace(src, i)
                if close_c < 0:
                    return None
                i = close_c + 1
                in_sig_clause = False
                continue
            end_b = _find_matching_brace(src, i)
            if end_b < 0:
                return None
            end = end_b + 1
            if end < n and src[end] == "\n":
                end += 1
            return (start, end)
        i += 1
    return None


# ---------------------------------------------------------------------------
# Tool Implementations (4 core MCP tools)
# ---------------------------------------------------------------------------

def tool_blood_context(args: dict[str, Any]) -> dict[str, Any]:
    tc = discover_toolchain()
    project_dir = Path(args.get("project_dir", ".")).resolve()
    include_skill = bool(args.get("include_skill_card", True))
    include_diff = bool(args.get("include_api_diff", True))
    map_filter = args.get("map_filter")

    result: dict[str, Any] = {
        "toolchain_version": tc.version,
        "blood_bin": str(tc.blood_bin),
        "blood_cc": tc.blood_cc,
        "native_ready": bool(tc.blood_cc),
    }

    if include_skill:
        skill_path = tc.share_dir / "skill" / "SKILL.md"
        if skill_path.is_file():
            text = skill_path.read_text(encoding="utf-8", errors="replace")
            # Extract compact "## Write this" + "## Pitfalls" sections for token efficiency
            m_write = re.search(r"(## Write this.*?)## Everyday", text, re.S)
            m_pit = re.search(r"(## Pitfalls.*?)## The CLI", text, re.S)
            card = ""
            if m_write:
                card += m_write.group(1).strip() + "\n\n"
            if m_pit:
                card += m_pit.group(1).strip()
            result["skill_quick_card"] = card.strip() or text[:2500]

    # Workspace signature map + compression telemetry
    if (project_dir / "package.blood").is_file() or (project_dir / "workspace.blood").is_file():
        cmd = ["map", "--sig"]
        if map_filter:
            cmd.append(str(map_filter))
        rc, out, err, dt_ms = run_blood(tc, cmd, project_dir)
        src_bytes = sum(
            p.stat().st_size
            for p in project_dir.rglob("*.blood")
            if ".blood" not in p.parts[:-1] and ".db" not in p.parts
        )
        result["workspace_map"] = {
            "ok": rc == 0,
            "elapsed_ms": round(dt_ms, 1),
            "source_bytes": src_bytes,
            "map_bytes": len(out.encode("utf-8")),
            "compression_pct": round(100.0 * len(out.encode("utf-8")) / max(src_bytes, 1), 1),
            "signatures": out.strip() if rc == 0 else err.strip(),
        }

    # Relevant API diff from migrations/api-diff.txt
    if include_diff:
        diff_path = tc.share_dir / "migrations" / "api-diff.txt"
        if diff_path.is_file():
            diff_lines = diff_path.read_text(encoding="utf-8", errors="replace").splitlines()
            removed = [l for l in diff_lines if l.startswith("- ")][:20]
            headers = [l for l in diff_lines if l.startswith("## ")]
            result["api_diff_summary"] = {
                "path": str(diff_path),
                "sections": headers,
                "sample_removed_or_changed": removed,
            }

    return result


def tool_blood_lookup(args: dict[str, Any]) -> dict[str, Any]:
    tc = discover_toolchain()
    INDEX.ensure_loaded(tc.share_dir)
    query = str(args.get("query", "")).strip()
    scope = str(args.get("scope", "all"))
    limit = min(max(int(args.get("limit", 12)), 1), 50)
    project_dir = args.get("project_dir")
    with_docs = bool(args.get("with_docs", False))

    extra = None
    if project_dir:
        p = Path(project_dir).resolve()
        if (p / "package.blood").is_file() or (p / "workspace.blood").is_file():
            extra = workspace_sig_entries(tc, p)

    t0 = time.perf_counter()
    matches = INDEX.search(query, scope=scope, limit=limit, extra_entries=extra)
    dt_ms = (time.perf_counter() - t0) * 1000.0

    out: dict[str, Any] = {
        "query": query,
        "toolchain": tc.version,
        "indexed_symbols": len(INDEX.entries),
        "elapsed_ms": round(dt_ms, 2),
        "matches": matches,
    }

    if with_docs and matches and project_dir:
        top_syms = [m["symbol"] for m in matches[:3]]
        rc, doc_out, _, _ = run_blood(tc, ["show", "--docs"] + top_syms, Path(project_dir).resolve())
        if rc == 0 and doc_out.strip():
            out["top_docs"] = doc_out.strip()[:3000]

    return out


def tool_blood_check_fix(args: dict[str, Any]) -> dict[str, Any]:
    tc = discover_toolchain()
    INDEX.ensure_loaded(tc.share_dir)
    project_dir = Path(args.get("project_dir", ".")).resolve()
    autofix = bool(args.get("autofix", False))
    files = args.get("files") or []

    applied_fixes: list[str] = []

    if autofix:
        rc_lf, out_lf, _, _ = run_blood(tc, ["lint", "--fix"], project_dir)
        if rc_lf == 0 and out_lf.strip():
            applied_fixes.append(f"blood lint --fix: {out_lf.strip()[:200]}")

    def run_check_once() -> tuple[dict[str, Any], float]:
        cmd = ["--json", "check"] + [str(f) for f in files]
        rc, out, err, dt_ms = run_blood(tc, cmd, project_dir)
        raw = out.strip() or err.strip()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {"ok": rc == 0, "diagnostics": [raw] if raw else []}
        return data, dt_ms

    data, dt_ms = run_check_once()
    raw_diags: list[str] = data.get("diagnostics", [])

    # Optional safe deterministic autofix loop (up to 6 passes) across 4 check-stage error classes:
    #   unhandled_failure (`?`), service_wiring (`needs`), moved_read_param (`.clone()`),
    #   and unambiguous single P1 unbound_name (`did you mean X?`).
    if autofix and not data.get("ok") and raw_diags:
        for _pass in range(6):
            progressed = False
            for raw_d in list(raw_diags[:5]):
                parsed = parse_diagnostic(raw_d)
                code = parsed["code"]
                fname = parsed.get("file")
                if not fname:
                    continue
                fpath = project_dir / fname
                if not fpath.is_file():
                    continue
                backup = fpath.read_text(encoding="utf-8")
                note = None
                if code == "unhandled_failure":
                    note = try_safe_autofix_unhandled_failure(tc, project_dir, parsed)
                elif code == "service_wiring":
                    note = try_safe_autofix_service_wiring(tc, project_dir, parsed, raw_d)
                elif code == "moved_read_param":
                    note = try_safe_autofix_moved_read_param(project_dir, parsed, raw_d)
                elif code == "unbound_name":
                    note = try_safe_autofix_unbound_single(project_dir, parsed, raw_d)
                if note:
                    new_data, dt_ms = run_check_once()
                    new_diags = new_data.get("diagnostics", [])
                    # Accept fix if check passes, error count shrinks, or the specific error vanished
                    if (
                        new_data.get("ok")
                        or len(new_diags) < len(raw_diags)
                        or raw_d not in new_diags
                    ):
                        applied_fixes.append(note)
                        data = new_data
                        raw_diags = new_diags
                        progressed = True
                        break
                    else:
                        fpath.write_text(backup, encoding="utf-8")
            if data.get("ok") or not progressed:
                break

    # Post-check lint autofixes: `blood lint --fix` (incl. P2 needless_clone) + `@derive(Copy)`
    if autofix and data.get("ok"):
        rc_lf2, out_lf2, _, _ = run_blood(tc, ["lint", "--fix"], project_dir)
        if rc_lf2 == 0 and out_lf2.strip() and ("fixed" in out_lf2.lower() or "applied" in out_lf2.lower()):
            applied_fixes.append(f"blood lint --fix: {out_lf2.strip().splitlines()[-1][:200]}")
        copy_notes = try_safe_autofix_unmarked_copy(tc, project_dir)
        if copy_notes:
            applied_fixes.extend(copy_notes)
            data, dt_ms = run_check_once()
            raw_diags = data.get("diagnostics", [])

    # Parse diagnostics and enrich unbound_name / dot_call with instant fuzzy "did_you_mean"
    ws_entries: list[SigEntry] | None = None
    enriched: list[dict[str, Any]] = []
    for raw_d in raw_diags:
        parsed = parse_diagnostic(raw_d)
        if parsed["code"] == "unbound_name":
            m_ub = UNBOUND_SYM_RE.search(raw_d)
            if m_ub:
                missing_sym = m_ub.group(1)
                if ws_entries is None:
                    ws_entries = workspace_sig_entries(tc, project_dir)
                sugs = INDEX.search(missing_sym, scope="all", limit=5, extra_entries=ws_entries)
                parsed["missing_symbol"] = missing_sym
                parsed["did_you_mean"] = [s["signature"] for s in sugs]
        elif parsed["code"] == "dot_call":
            m_dc = DOT_CALL_RE.search(raw_d)
            if m_dc:
                method = m_dc.group(1)
                sugs = INDEX.search(method, scope="all", limit=5)
                parsed["did_you_mean"] = [s["signature"] for s in sugs]
        enriched.append(parsed)

    res: dict[str, Any] = {
        "ok": bool(data.get("ok")),
        "elapsed_ms": round(dt_ms, 1),
        "rechecked_defs": data.get("rechecked"),
        "applied_fixes": applied_fixes,
        "diagnostics": enriched,
    }
    if not data.get("ok") and not enriched and data.get("message"):
        res["workspace_error"] = data.get("message")
    return res


def tool_blood_verify(args: dict[str, Any]) -> dict[str, Any]:
    tc = discover_toolchain()
    project_dir = Path(args.get("project_dir", ".")).resolve()
    mode = str(args.get("mode", "fast"))  # fast | deep | perf | vm
    targets = [str(t) for t in (args.get("targets") or [])]
    entry = args.get("entry")

    out: dict[str, Any] = {"mode": mode, "toolchain": tc.version}

    if mode == "perf":
        if not entry:
            # Read default entry from package.blood
            pkg_file = project_dir / "package.blood"
            if pkg_file.is_file():
                m = re.search(r'entry:\s*"([^"]+)"', pkg_file.read_text(encoding="utf-8"))
                if m:
                    entry = m.group(1)
        if not entry:
            return {"ok": False, "error": "Provide `entry` or set `entry:` in package.blood"}
        rc, stdout, stderr, dt_ms = run_blood(tc, ["profile", str(entry), "--alloc"], project_dir, timeout=120)
        out.update(
            {
                "ok": rc == 0,
                "elapsed_ms": round(dt_ms, 1),
                "entry": entry,
                "profile_output": (stdout + "\n" + stderr).strip(),
            }
        )
        return out

    test_cmd = ["test"] + targets
    if mode == "deep":
        test_cmd += ["--fuzz", "3s", "--engine", "vm"]
    elif mode == "vm" or not tc.blood_cc:
        test_cmd += ["--engine", "vm"]

    rc_t, out_t, err_t, dt_t = run_blood(tc, test_cmd, project_dir, timeout=120)
    rc_l, out_l, err_l, dt_l = run_blood(tc, ["lint"], project_dir, timeout=30)

    lint_warns = [
        l for l in (out_l + "\n" + err_l).splitlines()
        if l.strip() and not l.strip().startswith("ok: 0 lint")
    ]
    out.update(
        {
            "ok": rc_t == 0,
            "test_elapsed_ms": round(dt_t, 1),
            "test_output": (out_t + "\n" + err_t).strip(),
            "lint_ok": rc_l == 0 and not lint_warns,
            "lint_elapsed_ms": round(dt_l, 1),
            "lint_warnings": lint_warns,
        }
    )
    return out


def tool_blood_patch_fn(args: dict[str, Any]) -> dict[str, Any]:
    """
    Surgical function-level splice or `<<<SEARCH ... === ... >>>REPLACE` patcher + 6-class autofix
    with atomic rollback on unrecoverable errors. Cuts local-LLM edit output tokens 5-10x.
    """
    project_dir = Path(args.get("project_dir", ".")).resolve()
    rel_file = args.get("file")
    fn_name = args.get("fn_name")
    code = args.get("code")
    patch_text = args.get("patch")
    autofix = bool(args.get("autofix", True))
    rollback_on_error = bool(args.get("rollback_on_error", True))

    backups: dict[Path, str] = {}
    patch_notes: list[str] = []
    full_bytes = 0
    patch_bytes = 0

    def snapshot(p: Path) -> None:
        if p not in backups and p.is_file():
            backups[p] = p.read_text(encoding="utf-8")

    def restore_all() -> None:
        for p, orig in backups.items():
            p.write_text(orig, encoding="utf-8")

    if patch_text:
        matches = list(PATCH_BLOCK_RE.finditer(str(patch_text)))
        if not matches:
            return {"ok": False, "error": "No valid `<<<SEARCH file\\n...\\n===\\n...\\n>>>REPLACE` blocks found."}
        patch_bytes = len(str(patch_text).encode("utf-8"))
        for idx, m in enumerate(matches, 1):
            rel = m.group(1).strip()
            search = m.group(2)
            replace = m.group(3)
            target = (project_dir / rel).resolve()
            if not str(target).startswith(str(project_dir)) or not target.is_file():
                restore_all()
                return {"ok": False, "rolled_back": bool(backups), "error": f"Block {idx}: file '{rel}' not found."}
            snapshot(target)
            txt = target.read_text(encoding="utf-8")
            full_bytes += len(txt.encode("utf-8"))
            cnt = txt.count(search)
            if cnt != 1:
                restore_all()
                return {
                    "ok": False,
                    "rolled_back": True,
                    "error": f"Block {idx}: SEARCH matched {cnt} times in '{rel}' (must match exactly once).",
                }
            target.write_text(txt.replace(search, replace, 1), encoding="utf-8")
            patch_notes.append(f"{rel}: replaced {len(search)}B -> {len(replace)}B")
    elif rel_file and fn_name and code is not None:
        target = (project_dir / str(rel_file)).resolve()
        if not str(target).startswith(str(project_dir)) or not target.is_file():
            return {"ok": False, "error": f"File '{rel_file}' not found inside project_dir."}
        snapshot(target)
        src = backups[target]
        full_bytes = len(src.encode("utf-8"))
        span = _find_function_span(src, str(fn_name))
        if span is None:
            return {"ok": False, "error": f"Function '{fn_name}' not found in '{rel_file}'."}
        repl = str(code).rstrip("\n") + "\n"
        patch_bytes = len(repl.encode("utf-8"))
        target.write_text(src[: span[0]] + repl + src[span[1] :], encoding="utf-8")
        patch_notes.append(f"{rel_file}: spliced fn `{fn_name}` ({span[1] - span[0]}B -> {len(repl)}B)")
    else:
        return {
            "ok": False,
            "error": "Provide either `patch` (SEARCH/REPLACE blocks) or (`file`, `fn_name`, `code`).",
        }

    chk = tool_blood_check_fix({"project_dir": str(project_dir), "autofix": autofix})
    rolled_back = False
    if not chk["ok"] and rollback_on_error:
        restore_all()
        rolled_back = True

    return {
        "ok": chk["ok"],
        "rolled_back": rolled_back,
        "patch_notes": patch_notes,
        "applied_fixes": chk.get("applied_fixes", []),
        "elapsed_ms": chk.get("elapsed_ms"),
        "output_vs_full_file_pct": round(100.0 * patch_bytes / max(full_bytes, 1), 1),
        "diagnostics": chk.get("diagnostics", []),
    }


TOOLS: dict[str, dict[str, Any]] = {
    "blood_context": {
        "description": (
            "Get compact Blood syntax rules (from active SKILL.md), workspace typed signature map "
            "(`blood map --sig`), and breaking API diff summary (`api-diff.txt`). Auto-adapts to active Blood version."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Path to Blood package or workspace"},
                "map_filter": {"type": "string", "description": "Optional glob filter for blood map --sig"},
                "include_skill_card": {"type": "boolean", "default": True},
                "include_api_diff": {"type": "boolean", "default": True},
            },
            "required": ["project_dir"],
        },
        "handler": tool_blood_context,
    },
    "blood_lookup": {
        "description": (
            "Fast (<20ms) exact, glob, and fuzzy lookup across all 27,000+ std.sig, pkg.sig, and workspace symbols. "
            "Use before writing unfamiliar std/pkg calls."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Symbol name, glob, or typo (e.g. 'std.time.secs', 'std.bytes.*')"},
                "scope": {"type": "string", "enum": ["all", "std", "pkg"], "default": "all"},
                "limit": {"type": "integer", "default": 12},
                "project_dir": {"type": "string", "description": "Optional project dir to include workspace symbols & docs"},
                "with_docs": {"type": "boolean", "default": False},
            },
            "required": ["query"],
        },
        "handler": tool_blood_lookup,
    },
    "blood_check_fix": {
        "description": (
            "Run incremental `blood check`, automatically enrich `unbound_name`/`dot_call` errors with fuzzy "
            "`did_you_mean` signatures, and optionally apply 6-class deterministic autofixes "
            "(`lint --fix`, `?`, `needs`, `.clone()`, unambiguous P1 typo, `@derive(Copy)`)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "autofix": {"type": "boolean", "default": False},
                "files": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["project_dir"],
        },
        "handler": tool_blood_check_fix,
    },
    "blood_patch_fn": {
        "description": (
            "Surgically replace a single Blood function (`file` + `fn_name` + `code`) or apply compact "
            "`<<<SEARCH <file>\\n...\\n===\\n...\\n>>>REPLACE` blocks (matching `blood_patch.gbnf`), "
            "run 6-class deterministic autofix + `blood check`, and atomically roll back on unrecoverable errors."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "file": {"type": "string", "description": "Target .blood file (relative to project_dir) for fn splice mode"},
                "fn_name": {"type": "string", "description": "Top-level function name to replace"},
                "code": {"type": "string", "description": "Complete replacement function body/signature"},
                "patch": {"type": "string", "description": "One or more `<<<SEARCH file\\n...\\n===\\n...\\n>>>REPLACE` blocks"},
                "autofix": {"type": "boolean", "default": True},
                "rollback_on_error": {"type": "boolean", "default": True},
            },
            "required": ["project_dir"],
        },
        "handler": tool_blood_patch_fn,
    },
    "blood_verify": {
        "description": (
            "Run targeted verification on a Blood package: mode='fast' (native blood test + lint), "
            "'deep' (property fuzzing + lint), 'vm' (VM test runner), or 'perf' (hardware PMU + allocation profile)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "mode": {"type": "string", "enum": ["fast", "deep", "vm", "perf"], "default": "fast"},
                "targets": {"type": "array", "items": {"type": "string"}},
                "entry": {"type": "string", "description": "Entry symbol for mode='perf'"},
            },
            "required": ["project_dir"],
        },
        "handler": tool_blood_verify,
    },
}


# ---------------------------------------------------------------------------
# MCP JSON-RPC 2.0 stdio transport (supports newline-delimited & LSP framing)
# ---------------------------------------------------------------------------

def handle_rpc(req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "blood-agent-mcp", "version": "0.2.0"},
            },
        }
    if method == "tools/list":
        tool_list = [
            {
                "name": name,
                "description": spec["description"],
                "inputSchema": spec["inputSchema"],
            }
            for name, spec in TOOLS.items()
        ]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tool_list}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in TOOLS:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {name}"},
            }
        try:
            payload = TOOLS[name]["handler"](arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }
    if req_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def serve_stdio() -> None:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        line = stdin.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith(b"content-length:"):
            length = int(stripped.split(b":", 1)[1].strip())
            # Consume remaining headers until blank line
            while True:
                h = stdin.readline()
                if not h or h in (b"\r\n", b"\n"):
                    break
            body = stdin.read(length)
            framed = True
        else:
            body = stripped
            framed = False
        try:
            req = json.loads(body.decode("utf-8"))
        except Exception:
            continue
        resp = handle_rpc(req)
        if resp is not None:
            raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
            if framed:
                stdout.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
            else:
                stdout.write(raw + b"\n")
            stdout.flush()


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--cli":
        tool_name = sys.argv[2]
        raw_args = sys.argv[3] if len(sys.argv) >= 4 else "{}"
        if tool_name not in TOOLS:
            print(f"Unknown tool: {tool_name}. Available: {', '.join(TOOLS)}", file=sys.stderr)
            return 2
        res = TOOLS[tool_name]["handler"](json.loads(raw_args))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    serve_stdio()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
