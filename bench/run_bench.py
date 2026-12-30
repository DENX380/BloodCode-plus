#!/usr/bin/env python3
"""
Blood-Agent-Bench: language-agnostic black-box cross-language benchmark runner.
Builds, verifies correctness + edge cases + stress runtime + binary size + LOC
for Blood, Rust, Go, and Python across all tasks in bench/tasks/.
"""

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BENCH_ROOT = Path(__file__).resolve().parent
TASKS_DIR = BENCH_ROOT / "tasks"
sys.path.insert(0, str(BENCH_ROOT.parent / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain


def load_verifier(task_dir: Path):
    spec = importlib.util.spec_from_file_location(f"verify_{task_dir.name}", task_dir / "verify.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.verify


def build_lang(lang: str, task_dir: Path, tc, env) -> tuple[list[str], float, int, int, int]:
    """Returns (run_cmd, build_ms, bin_bytes, loc, src_bytes)."""
    if lang == "blood":
        bdir = task_dir / "blood"
        src = bdir / "main.blood"
        out = bdir / "bin_release"
        t0 = time.perf_counter()
        res = subprocess.run(
            [str(tc.blood_bin), "build", "--release", "-o", str(out)],
            cwd=bdir, env=env, capture_output=True, text=True, timeout=60,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        if res.returncode != 0:
            raise RuntimeError(f"Blood build failed:\n{res.stdout}\n{res.stderr}")
        raw = src.read_bytes()
        return [str(out)], dt, out.stat().st_size, raw.count(b"\n"), len(raw)

    if lang == "rust":
        rdir = task_dir / "rust"
        src = rdir / "main.rs"
        out = rdir / "bin_release"
        t0 = time.perf_counter()
        res = subprocess.run(
            ["rustc", "-C", "opt-level=3", "-C", "target-cpu=x86-64-v3", str(src), "-o", str(out)],
            cwd=rdir, env=env, capture_output=True, text=True, timeout=60,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        if res.returncode != 0:
            raise RuntimeError(f"Rust build failed:\n{res.stderr}")
        raw = src.read_bytes()
        return [str(out)], dt, out.stat().st_size, raw.count(b"\n"), len(raw)

    if lang == "go":
        gdir = task_dir / "go"
        src = gdir / "main.go"
        out = gdir / "bin_release"
        t0 = time.perf_counter()
        res = subprocess.run(
            ["go", "build", "-o", str(out), str(src)],
            cwd=gdir, env=env, capture_output=True, text=True, timeout=60,
        )
        dt = (time.perf_counter() - t0) * 1000.0
        if res.returncode != 0:
            raise RuntimeError(f"Go build failed:\n{res.stderr}")
        raw = src.read_bytes()
        return [str(out)], dt, out.stat().st_size, raw.count(b"\n"), len(raw)

    if lang == "python":
        src = task_dir / "python" / "main.py"
        raw = src.read_bytes()
        return [sys.executable, str(src)], 0.0, 0, raw.count(b"\n"), len(raw)

    raise ValueError(lang)


def main() -> int:
    custom_home = BENCH_ROOT.parent / "build"
    if (custom_home / "bin" / "blood").is_file() and "BLOOD_HOME" not in os.environ:
        os.environ["BLOOD_HOME"] = str(custom_home)
    tc = discover_toolchain()
    env = build_env(tc.blood_bin, tc.blood_cc)
    tasks = sorted(p for p in TASKS_DIR.iterdir() if p.is_dir() and (p / "verify.py").is_file())
    langs = ["blood", "rust", "go", "python"]
    fp_mode = os.environ.get("BLOOD_FP_CONTRACT", "off")

    print(f"Blood-Agent-Bench | {tc.version} | BLOOD_FP_CONTRACT={fp_mode} | tasks={len(tasks)} | langs={langs}\n")
    summary: dict[str, dict] = {
        l: {"passed": 0, "total": 0, "stress_ms": 0.0, "build_ms": 0.0, "bin_kb": 0.0, "loc": 0}
        for l in langs
    }
    detailed = []

    for tdir in tasks:
        verify_fn = load_verifier(tdir)
        print(f"=== {tdir.name} ===")
        for lang in langs:
            summary[lang]["total"] += 1
            try:
                cmd, build_ms, bin_bytes, loc, src_bytes = build_lang(lang, tdir, tc, env)
                metrics = verify_fn(cmd)
                stress_ms = metrics["stress_ms"]
                summary[lang]["passed"] += 1
                summary[lang]["stress_ms"] += stress_ms
                summary[lang]["build_ms"] += build_ms
                summary[lang]["bin_kb"] += bin_bytes / 1024.0
                summary[lang]["loc"] += loc
                detailed.append(
                    {
                        "task": tdir.name,
                        "lang": lang,
                        "ok": True,
                        "build_ms": round(build_ms, 1),
                        "stress_ms": stress_ms,
                        "bin_kb": round(bin_bytes / 1024.0, 1),
                        "loc": loc,
                    }
                )
                print(
                    f"  [PASS] {lang:6s} | stress={stress_ms:7.1f} ms | build={build_ms:6.1f} ms | "
                    f"bin={bin_bytes/1024.0:7.1f} KB | loc={loc:3d}"
                )
            except Exception as exc:
                detailed.append({"task": tdir.name, "lang": lang, "ok": False, "error": str(exc)})
                print(f"  [FAIL] {lang:6s} | {exc}")

    print(f"\n=== AGGREGATE SCOREBOARD (all {len(tasks)} tasks) ===")
    print(f"{'Lang':8s} {'Pass':7s} {'Total Stress':>14s} {'Avg Build':>11s} {'Avg Bin KB':>12s} {'Total LOC':>10s}")
    for l in langs:
        s = summary[l]
        n = max(s["passed"], 1)
        print(
            f"{l:8s} {s['passed']}/{s['total']:<5d} {s['stress_ms']:11.1f} ms "
            f"{s['build_ms']/n:8.1f} ms {s['bin_kb']/n:9.1f} KB {s['loc']:10d}"
        )

    out_json = BENCH_ROOT / "last_results.json"
    out_json.write_text(json.dumps({"toolchain": tc.version, "summary": summary, "detailed": detailed}, indent=2))
    print(f"\nSaved JSON report -> {out_json}")
    return 0 if all(s["passed"] == s["total"] for s in summary.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
