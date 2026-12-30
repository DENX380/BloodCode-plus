import subprocess
import time

def verify(cmd: list[str]) -> dict:
    # 1. Empty + runs > 255 + binary bytes (0x00, 0xFF)
    for payload in [b"", b"a", b"A" * 600 + b"\x00\xff\xff\x00" + b"Z" * 255]:
        re = subprocess.run(cmd + ["encode"], input=payload, capture_output=True, timeout=10)
        assert re.returncode == 0
        rd = subprocess.run(cmd + ["decode"], input=re.stdout, capture_output=True, timeout=10)
        assert rd.returncode == 0
        assert rd.stdout == payload, f"Roundtrip mismatch len {len(payload)}"

    # 2. Invalid streams rejected
    for bad in [b"\x01", b"\x00A"]:
        rb = subprocess.run(cmd + ["decode"], input=bad, capture_output=True, timeout=10)
        assert rb.returncode != 0, f"Expected decode failure on {bad!r}"

    # 3. Stress: 4 MB structured binary payload encode + decode
    stress_data = (b"X" * 120 + b"\x01\x02\x03\x04" + b"Y" * 300 + b"\x00" * 80) * 8000
    t0 = time.perf_counter()
    re = subprocess.run(cmd + ["encode"], input=stress_data, capture_output=True, timeout=30)
    assert re.returncode == 0
    rd = subprocess.run(cmd + ["decode"], input=re.stdout, capture_output=True, timeout=30)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert rd.returncode == 0 and rd.stdout == stress_data
    return {"stress_ms": round(stress_ms, 1)}
