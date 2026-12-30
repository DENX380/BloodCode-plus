import hashlib
import subprocess
import time

def py_merkle(lines: list[str]) -> str:
    nodes = [hashlib.sha256(l.encode("utf-8")).digest() for l in lines if l]
    if not nodes:
        return hashlib.sha256(b"").hexdigest()
    while len(nodes) > 1:
        nxt = []
        for i in range(0, len(nodes), 2):
            left = nodes[i]
            right = nodes[i + 1] if i + 1 < len(nodes) else left
            nxt.append(hashlib.sha256(left + right).digest())
        nodes = nxt
    return nodes[0].hex()

def verify(cmd: list[str]) -> dict:
    # 1. Sample: odd number of leaves (5) + empty input
    sample_lines = ["tx:1", "tx:2", "tx:3", "tx:4", "tx:5"]
    want = py_merkle(sample_lines)
    r = subprocess.run(cmd, input="\n".join(sample_lines) + "\n", capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, f"Sample failed: {r.stderr}"
    assert r.stdout.strip() == want, f"Mismatch: got={r.stdout.strip()} want={want}"

    r_empty = subprocess.run(cmd, input="", capture_output=True, text=True, timeout=15)
    assert r_empty.returncode == 0
    assert r_empty.stdout.strip() == py_merkle([])

    # 2. Stress: 16,384 leaves (32,767 SHA-256 hashes!)
    big_lines = [f"block_tx_{i:06d}_payload_v1" for i in range(16_384)]
    big_in = "\n".join(big_lines) + "\n"
    want_big = py_merkle(big_lines)

    t0 = time.perf_counter()
    r2 = subprocess.run(cmd, input=big_in, capture_output=True, text=True, timeout=30)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.returncode == 0, f"Stress failed: {r2.stderr}"
    assert r2.stdout.strip() == want_big, f"Stress mismatch: got={r2.stdout.strip()} want={want_big}"
    return {"stress_ms": round(stress_ms, 1)}
