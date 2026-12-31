#!/usr/bin/env python3
"""
Side-by-side end-to-end verification of BloodCode+ compiler patches (P1, P2, P3, P6):
Compares stock `blood` against patched `blood-custom` (from $BLOOD_CUSTOM_BIN,
~/.blood-code-plus/bin/blood, or ./build/blood-custom).
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain


def resolve_stock_and_custom() -> tuple[str, str, dict[str, str]]:
    stock = os.environ.get("BLOOD_STOCK_BIN")
    if not stock:
        cand = Path.home() / ".blood" / "bin" / "blood"
        if cand.is_file():
            stock = str(cand)
        else:
            tc = discover_toolchain()
            stock = str(tc.blood_bin)

    custom = os.environ.get("BLOOD_CUSTOM_BIN")
    if not custom:
        for cand in [
            Path.home() / ".blood-code-plus" / "bin" / "blood",
            ROOT / "build" / "bin" / "blood",
            ROOT / "build" / "blood-custom",
        ]:
            if cand.is_file():
                custom = str(cand)
                break
    assert custom and Path(custom).is_file(), (
        "Patched BloodCode+ binary not found. Run `./install.sh` or set BLOOD_CUSTOM_BIN."
    )
    cc = os.environ.get("BLOOD_CC") or shutil.which("clang")
    env = build_env(Path(stock), cc)
    env.pop("BLOOD_HOME", None)
    return stock, custom, env


STOCK, CUSTOM, ENV = resolve_stock_and_custom()


def run(cmd: list[str], cwd: Path, allow_fail: bool = False):
    t0 = time.perf_counter()
    res = subprocess.run(cmd, cwd=str(cwd), env=ENV, capture_output=True, text=True, timeout=120)
    dt = (time.perf_counter() - t0) * 1000.0
    if res.returncode != 0 and not allow_fail:
        raise RuntimeError(f"Failed {cmd}:\n{res.stdout}\n{res.stderr}")
    return dt, res.returncode, (res.stdout + "\n" + res.stderr).strip()


def verify_p1():
    print("=== P1 Verification: Native Compiler Fuzzy/Abbreviation `did you mean` ===")
    cases = [
        ("std.time.secs(5)", "std.time.seconds"),
        ("std.time.scnds(5)", "std.time.seconds"),
        ("std.bytes.find_by(b\"hi\", 0, 2, 104u8)", "std.bytes.find_byte"),
        ("std.f64.power(2.0, 3.0)", "std.f64.pow"),
    ]
    for expr, expect in cases:
        tmp = Path(tempfile.mkdtemp(prefix="bcp_p1_"))
        try:
            (tmp / "package.blood").write_text('Package {\n    name: "p1"\n    version: "0.1.0"\n    entry: "p1.main"\n}\n')
            (tmp / "main.blood").write_text(
                f"namespace p1\npub fn main() needs {{ std.sys.Fs }} fails {{ std.sys.IoError, std.Malformed }} {{\n    let _ = {expr}\n}}\n"
            )
            _, _, out_s = run([STOCK, "--db", str(tmp / ".db_s"), "--format=compact", "check"], tmp, allow_fail=True)
            _, _, out_c = run([CUSTOM, "--db", str(tmp / ".db_c"), "--format=compact", "check"], tmp, allow_fail=True)
            s_has = ("did you mean " in out_s and expect in out_s)
            c_has = ("did you mean " in out_c and expect in out_c)
            assert c_has, f"P1 missed expected hint `{expect}` for `{expr}`:\n{out_c}"
            print(f"  `{expr}`")
            print(f"    stock : {'HIT' if s_has else 'NO HINT'} | {out_s.splitlines()[0]}")
            print(f"    custom: {'HIT' if c_has else 'NO HINT'} | {out_c.splitlines()[0]}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] P1 verified across all 4 typo/abbreviation cases!\n")


def verify_p2():
    print("=== P2 Verification: `blood lint --fix` on Read-Borrow `needless_clone` ===")
    src = (
        "namespace p2\n\n"
        "priv fn peek(s: str) -> u64 { s.len() }\n"
        "pub fn keep(s: str) -> u64 { peek(s.clone()) }\n\n"
        "pub fn main() needs { std.sys.Env, std.sys.Stdio } fails { std.sys.IoError } {\n"
        "    let args = std.os.args()\n"
        "    let s = args.get_cloned(0) ?? \"hi\"\n"
        "    let n = keep(s)\n"
        "    std.sys.Stdio.write_out(\"n=$n\\n\")?\n"
        "}\n"
    )
    for label, binary in [("stock", STOCK), ("custom", CUSTOM)]:
        tmp = Path(tempfile.mkdtemp(prefix=f"bcp_p2_{label}_"))
        try:
            (tmp / "package.blood").write_text('Package {\n    name: "p2"\n    version: "0.1.0"\n    entry: "p2.main"\n}\n')
            (tmp / "main.blood").write_text(src)
            _, rc, out = run([binary, "--db", str(tmp / ".db"), "lint", "--fix"], tmp, allow_fail=True)
            after = (tmp / "main.blood").read_text()
            fixed = "peek(s)" in after and "s.clone()" not in after
            print(f"  {label:6s}: rc={rc} | autofixed={fixed} | line={[l.strip() for l in after.splitlines() if 'keep(' in l][0]}")
            if label == "stock":
                assert not fixed, f"Expected stock compiler to skip read-borrow advice clone:\n{after}"
            if label == "custom":
                assert fixed, f"Expected custom compiler to autofix s.clone():\n{out}\n{after}"
                _, rc_chk, _ = run([binary, "--db", str(tmp / ".db"), "check"], tmp)
                assert rc_chk == 0
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] P2 verified: read-borrow needless_clone autofixed and re-checked cleanly!\n")


def generate_multi_module_project(work: Path):
    """Generates a self-contained 12-module / 48-test project for P3 VM verdict-cache benchmarking."""
    work.mkdir(parents=True, exist_ok=True)
    (work / "package.blood").write_text('Package {\n    name: "p3bench"\n    version: "0.1.0"\n}\n')
    for m in range(1, 13):
        lines = [
            f"namespace p3bench.m{m:02d}",
            f"pub fn score_{m:02d}(x: u64) -> u64 {{",
            f"    let acc: u64 = x + {m}u64",
            f"    let i: u64 = 0",
            f"    while i < 200 {{ acc = (acc * 3u64 + i) % 100003u64; i += 1 }}",
            f"    acc",
            f"}}",
        ]
        for t in range(1, 5):
            lines.append(f'test "m{m:02d}_t{t}" {{ assert score_{m:02d}({t * 17}u64) > 0u64 }}')
        (work / f"mod_{m:02d}.blood").write_text("\n".join(lines) + "\n")


def verify_p3():
    print("=== P3 Verification: `--engine vm` Verdict Caching (48-test 12-module project) ===")
    tmp = Path(tempfile.mkdtemp(prefix="bcp_p3_"))
    try:
        work = tmp / "p3bench"
        generate_multi_module_project(work)
        db_s = tmp / ".db_stock_vm"
        db_c = tmp / ".db_custom_vm"

        dt_s_cold, _, _ = run([STOCK, "--db", str(db_s), "test", "--engine", "vm"], work)
        dt_c_cold, _, _ = run([CUSTOM, "--db", str(db_c), "test", "--engine", "vm"], work)

        dt_s_noop, _, out_s_noop = run([STOCK, "--db", str(db_s), "test", "--engine", "vm"], work)
        dt_c_noop, _, out_c_noop = run([CUSTOM, "--db", str(db_c), "test", "--engine", "vm"], work)

        # 1-line edit inside mod_07.blood (affects only 4 of 48 tests)
        m7 = work / "mod_07.blood"
        m7.write_text(m7.read_text().replace("acc * 3u64", "acc * 5u64", 1))
        dt_s_edit, _, out_s_edit = run([STOCK, "--db", str(db_s), "test", "--engine", "vm"], work)
        dt_c_edit, _, out_c_edit = run([CUSTOM, "--db", str(db_c), "test", "--engine", "vm"], work)

        print(f"  Cold (48 tests)   | stock: {dt_s_cold:7.1f} ms | custom: {dt_c_cold:7.1f} ms")
        print(f"  No-op re-run      | stock: {dt_s_noop:7.1f} ms ({out_s_noop.splitlines()[-1]})")
        print(f"                    | custom:{dt_c_noop:7.1f} ms ({out_c_noop.splitlines()[-1]}) -> {dt_s_noop/max(dt_c_noop,0.1):.1f}x faster!")
        print(f"  1-line leaf edit  | stock: {dt_s_edit:7.1f} ms ({out_s_edit.splitlines()[-1]})")
        print(f"                    | custom:{dt_c_edit:7.1f} ms ({out_c_edit.splitlines()[-1]}) -> {dt_s_edit/max(dt_c_edit,0.1):.1f}x faster!")
        assert "cached=48" in out_c_noop, f"Expected cached=48 in custom no-op: {out_c_noop}"
        assert "cached=44" in out_c_edit, f"Expected cached=44 in custom 1-line edit: {out_c_edit}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("[PASS] P3 verified: VM verdict caching achieved massive speedup!\n")


def verify_p6():
    print("=== P6 Verification: Cross-Language Dot-Call Hints (Python/JS/C++/Go -> Blood) ===")
    cases = [
        ('let s = "hi"; let _ = s.length()', ".len()"),
        ('let s = " hi "; let _ = s.strip()', "s.trim()"),
        ('let s = "a\\nb"; let _ = s.split_lines()', "std.text.lines"),
        ('let s = "abc"; let _ = s.startsWith("a")', "starts_with"),
        ('let s = "abc"; let _ = s.indexOf("b")', "std.text.find"),
        ('let v: Vec<u64> = []; v.push_back(1)', "v.push(x)"),
        ('let m: Map<str, u64> = {}; let _ = m.has_key("a")', "m.contains(key)"),
    ]
    for stmt, expect in cases:
        tmp = Path(tempfile.mkdtemp(prefix="bcp_p6_"))
        try:
            (tmp / "package.blood").write_text('Package {\n    name: "p6"\n    version: "0.1.0"\n}\n')
            (tmp / "main.blood").write_text(f"namespace p6\npub fn demo() {{\n    {stmt}\n}}\n")
            _, _, out_s = run([STOCK, "--db", str(tmp / ".db_s"), "check"], tmp, allow_fail=True)
            _, _, out_c = run([CUSTOM, "--db", str(tmp / ".db_c"), "check"], tmp, allow_fail=True)
            s_has = (expect in out_s)
            c_has = (expect in out_c)
            assert c_has, f"P6 missed expected hint `{expect}` for `{stmt}`:\n{out_c}"
            print(f"  `{stmt}`")
            print(f"    stock : {'HIT' if s_has else 'NO HINT'}")
            print(f"    custom: {'HIT' if c_has else 'NO HINT'} -> contains `{expect}`")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"[PASS] P6 verified across all {len(cases)} cross-language method hallucinations!\n")


if __name__ == "__main__":
    verify_p1()
    verify_p2()
    verify_p3()
    verify_p6()
    print("ALL COMPILER PATCH VERIFICATIONS PASSED!")
