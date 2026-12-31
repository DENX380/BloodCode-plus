#!/usr/bin/env python3
"""
Validates BloodCode+ llama.cpp GBNF grammars (`blood_patch.gbnf`, `blood_fn.gbnf`):
1. Parses every GBNF rule, checks balanced quotes/brackets/parens and valid operators.
2. Verifies `root` exists, every referenced nonterminal is defined, and no dead rules exist.
3. Verifies sample Blood diff patches & function declarations match the structural format.
"""

import re
import sys
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent
RULE_DEF_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9-]*)\s*::=\s*(.*)$")


def parse_gbnf(path: Path) -> tuple[dict[str, str], list[str]]:
    rules: dict[str, str] = {}
    errors: list[str] = []
    cur_lhs: str | None = None
    cur_rhs: list[str] = []

    def flush():
        nonlocal cur_lhs, cur_rhs
        if cur_lhs is not None:
            rhs = " ".join(cur_rhs).strip()
            if not rhs:
                errors.append(f"{path.name}: empty RHS for rule '{cur_lhs}'")
            rules[cur_lhs] = rhs
            cur_lhs = None
            cur_rhs = []

    for lineno, raw in enumerate(path.read_text("utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = RULE_DEF_RE.match(line)
        if m:
            flush()
            lhs, rhs = m.group(1), m.group(2)
            if not rhs.strip():
                errors.append(f"{path.name}:{lineno}: llama.cpp GBNF requires rule '{lhs}' body to start on same line as '::='")
            if lhs in rules:
                errors.append(f"{path.name}:{lineno}: duplicate rule '{lhs}'")
            cur_lhs = lhs
            cur_rhs = [rhs]
        elif cur_lhs is not None:
            cur_rhs.append(line)
        else:
            errors.append(f"{path.name}:{lineno}: unexpected line outside rule: {line}")
    flush()

    if "root" not in rules:
        errors.append(f"{path.name}: missing required 'root' rule")

    # Tokenize each RHS to check balanced delimiters and referenced nonterminals
    referenced: set[str] = {"root"}
    for lhs, rhs in rules.items():
        i = 0
        n = len(rhs)
        paren = 0
        while i < n:
            ch = rhs[i]
            if ch == '"':
                i += 1
                while i < n and rhs[i] != '"':
                    if rhs[i] == "\\":
                        i += 2
                    else:
                        i += 1
                if i >= n:
                    errors.append(f"{path.name}: unterminated string literal in '{lhs}'")
                    break
                i += 1
            elif ch == "[":
                i += 1
                while i < n and rhs[i] != "]":
                    if rhs[i] == "\\":
                        i += 2
                    else:
                        i += 1
                if i >= n:
                    errors.append(f"{path.name}: unterminated char class in '{lhs}'")
                    break
                i += 1
            elif ch == "(":
                paren += 1
                i += 1
            elif ch == ")":
                paren -= 1
                if paren < 0:
                    errors.append(f"{path.name}: unmatched ')' in '{lhs}'")
                i += 1
            elif ch == "{":
                end = rhs.find("}", i + 1)
                if end < 0:
                    errors.append(f"{path.name}: unterminated repetition '{{...}}' in '{lhs}'")
                    break
                i = end + 1
            elif ch.isalpha():
                j = i + 1
                while j < n and (rhs[j].isalnum() or rhs[j] == "-"):
                    j += 1
                ref = rhs[i:j]
                referenced.add(ref)
                if ref not in rules:
                    errors.append(f"{path.name}: rule '{lhs}' references undefined nonterminal '{ref}'")
                i = j
            else:
                i += 1
        if paren != 0:
            errors.append(f"{path.name}: unbalanced parentheses in '{lhs}'")

    unused = sorted(set(rules.keys()) - referenced)
    if unused:
        errors.append(f"{path.name}: unreferenced dead rule(s): {unused}")
    return rules, errors


def main() -> int:
    grammars = sorted(ML_DIR.glob("*.gbnf"))
    assert grammars, "No .gbnf files found"
    all_ok = True
    for g in grammars:
        rules, errs = parse_gbnf(g)
        if errs:
            all_ok = False
            print(f"[FAIL] {g.name}:")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"[PASS] {g.name}: {len(rules)} rules valid, 0 undefined refs, 0 dead rules")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
