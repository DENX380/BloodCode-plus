import subprocess
import time

def verify(cmd: list[str]) -> dict:
    cases = [
        ("1 + 2 * 3", "7"),
        ("(1 + 2) * (10 - 4) / 3", "6"),
        ("-5 + -(3 * -2)", "1"),
        ("let x = 10; let y = x * 2 + 5; y - 3", "22"),
        ("let a = 100; let b = a / 3; b * 3 + (a - b * 3)", "100"),
    ]
    inp = "\n".join(expr for expr, _ in cases) + "\n"
    r = subprocess.run(cmd, input=inp, capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, f"Eval failed: {r.stderr}"
    got = [l.strip() for l in r.stdout.splitlines() if l.strip()]
    want = [ans for _, ans in cases]
    assert got == want, f"got={got} want={want}"

    # Error cases must exit non-zero
    for bad in ["10 / 0\n", "let x = 1; x + y\n", "(1 + 2\n"]:
        rb = subprocess.run(cmd, input=bad, capture_output=True, text=True, timeout=10)
        assert rb.returncode != 0, f"Expected failure on {bad!r}"

    # Stress test: 50,000 expressions
    stress_inp = "".join(
        f"let x = {i}; let y = (x * 3 + 7) / 2; y - x + (x * 2)\n" for i in range(1, 50_001)
    )
    t0 = time.perf_counter()
    rs = subprocess.run(cmd, input=stress_inp, capture_output=True, text=True, timeout=30)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert rs.returncode == 0, f"Stress eval failed: {rs.stderr}"
    out_lines = rs.stdout.splitlines()
    assert len(out_lines) == 50_000
    assert out_lines[-1].strip() == str(((50000 * 3 + 7) // 2) - 50000 + 100000)
    return {"stress_ms": round(stress_ms, 1)}
