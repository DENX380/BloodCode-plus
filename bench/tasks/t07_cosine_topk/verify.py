import math
import subprocess
import time

def py_oracle(n: int) -> list[str]:
    dim = 64
    st = 1
    mat = []
    for _ in range(n):
        row = []
        for _ in range(dim):
            st = (st * 1103515245 + 12345) & 0xFFFFFFFF
            v = (((st >> 16) % 2001) - 1000) * 0.001
            row.append(v)
        mat.append(row)
    q = [mat[0][j] + 0.05 * ((j % 5) - 2) for j in range(dim)]
    qn = math.sqrt(sum(x * x for x in q))
    scores = []
    for idx, row in enumerate(mat):
        dot = sum(a * b for a, b in zip(row, q))
        rn = math.sqrt(sum(x * x for x in row))
        sc = dot / (rn * qn) if rn * qn > 1e-12 else 0.0
        scores.append((sc, -idx, idx))
    scores.sort(reverse=True)
    return [f"{idx}:{int(sc * 1000.0)}" for sc, _, idx in scores[:5]]

def verify(cmd: list[str]) -> dict:
    # 1. Sample: N = 500
    want = py_oracle(500)
    r = subprocess.run(cmd + ["500"], capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, f"Sample failed: {r.stderr}"
    got = r.stdout.strip().splitlines()
    assert len(got) == 5, f"Expected 5 lines, got {got}"
    for g, w in zip(got, want):
        gi, gs = map(int, g.split(":"))
        wi, ws = map(int, w.split(":"))
        assert gi == wi and abs(gs - ws) <= 1, f"Mismatch: got={got} want={want}"

    # 2. Stress: N = 12,000 x 64
    t0 = time.perf_counter()
    r2 = subprocess.run(cmd + ["12000"], capture_output=True, text=True, timeout=60)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.returncode == 0, f"Stress failed: {r2.stderr}"
    got2 = r2.stdout.strip().splitlines()
    assert len(got2) == 5 and got2[0].startswith("0:"), f"Unexpected top1: {got2}"
    return {"stress_ms": round(stress_ms, 1)}
