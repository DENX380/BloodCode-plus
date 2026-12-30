#!/usr/bin/env python3
"""Verify all 8 Blood agent recipes: check + test + lint + WASM Node.js smoke test."""

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain

tc = discover_toolchain()
env = build_env(tc.blood_bin, tc.blood_cc)
print(f"Verifying recipes with: {tc.version} (BLOOD_CC={tc.blood_cc})\n")

recipes = sorted(p for p in ROOT.iterdir() if p.is_dir() and (p / "package.blood").is_file())
failures = 0

for rdir in recipes:
    t0 = time.perf_counter()
    rc_c = subprocess.run([str(tc.blood_bin), "--format=compact", "check"], cwd=rdir, env=env, capture_output=True, text=True)
    rc_t = subprocess.run([str(tc.blood_bin), "test"], cwd=rdir, env=env, capture_output=True, text=True)
    rc_l = subprocess.run([str(tc.blood_bin), "lint"], cwd=rdir, env=env, capture_output=True, text=True)
    dt = (time.perf_counter() - t0) * 1000.0

    lint_lines = [l for l in rc_l.stdout.splitlines() if l.strip() and not l.strip().startswith("ok: 0 lint")]
    ok = (rc_c.returncode == 0 and rc_t.returncode == 0 and rc_l.returncode == 0 and not lint_lines)
    extra = ""

    # Extra Node.js runtime verification for WASM recipe!
    if rdir.name == "07_wasm_module" and ok:
        wasm_out = rdir / "out.wasm"
        rc_w = subprocess.run(
            [str(tc.blood_bin), "build", "r07_wasm_module.count_primes",
             "--target", "wasm32-unknown-unknown", "--emit", "cdylib", "--opt", "z", "-o", str(wasm_out)],
            cwd=rdir, env=env, capture_output=True, text=True,
        )
        if rc_w.returncode != 0:
            ok = False
            extra = f" WASM build failed: {rc_w.stderr}"
        else:
            sz = wasm_out.stat().st_size
            rc_n = subprocess.run(
                ["node", "-e",
                 f"const fs=require('fs');const m=new WebAssembly.Module(fs.readFileSync({str(wasm_out)!r}));"
                 "const i=new WebAssembly.Instance(m,{});"
                 "const p=i.exports.count_primes(10000n);"
                 "if(p!==1229n) process.exit(1);"
                 "console.log('node_wasm_ok primes(10000)='+p);"],
                capture_output=True, text=True,
            )
            wasm_out.unlink(missing_ok=True)
            if rc_n.returncode != 0:
                ok = False
                extra = f" Node WASM failed: {rc_n.stderr}"
            else:
                extra = f" | wasm={sz}B ({rc_n.stdout.strip()})"

    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {rdir.name:26s} ({dt:6.0f} ms) | {rc_t.stdout.strip().splitlines()[-1] if rc_t.stdout.strip() else ''}{extra}")
    if not ok:
        failures += 1
        if rc_c.returncode != 0:
            print("  CHECK:", rc_c.stdout, rc_c.stderr)
        if rc_t.returncode != 0:
            print("  TEST:", rc_t.stdout, rc_t.stderr)
        if rc_l.stdout.strip() or rc_l.returncode != 0:
            print("  LINT:", rc_l.stdout, rc_l.stderr)

print(f"\nSummary: {len(recipes) - failures}/{len(recipes)} recipes passed (0 lint warnings).")
sys.exit(1 if failures else 0)
