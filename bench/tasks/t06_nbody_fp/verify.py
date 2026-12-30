import subprocess
import time

def verify(cmd: list[str]) -> dict:
    # 1. Sanity check: 1,000 steps
    r = subprocess.run(cmd + ["1000"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, f"Sample failed: {r.stderr}"
    parts = dict(tok.split("=") for tok in r.stdout.strip().split())
    e0 = int(parts["e0_1e9"])
    e1 = int(parts["e1_1e9"])
    assert abs(e0 - (-169075163)) <= 2, f"Unexpected e0: {e0}"
    assert abs(e1 - (-169087605)) <= 5, f"Unexpected e1: {e1}"

    # 2. Stress check: 2,000,000 steps (fits comfortably under Python timeout too)
    # Use 2,000,000 steps for compiled languages? Keep identical input for fair apples-to-apples!
    # 250,000 steps takes ~1.5s in Python and ~5-15 ms in Blood/Rust/Go; let's use 500,000 steps.
    t0 = time.perf_counter()
    r2 = subprocess.run(cmd + ["500000"], capture_output=True, text=True, timeout=60)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.returncode == 0, f"Stress failed: {r2.stderr}"
    p2 = dict(tok.split("=") for tok in r2.stdout.strip().split())
    assert abs(int(p2["e0_1e9"]) - (-169075163)) <= 2
    assert abs(int(p2["e1_1e9"]) - int(p2["e0_1e9"])) < 500_000
    return {"stress_ms": round(stress_ms, 1)}
