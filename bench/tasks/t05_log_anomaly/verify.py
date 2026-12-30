import json
import subprocess
import tempfile
import time
from pathlib import Path

def verify(cmd: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as td:
        p1 = Path(td) / "small.log"
        # /ok: 10 reqs, 0 err, max 500 -> normal
        # /slow: 20 reqs, latencies 1000..19000 + 200000 -> p95 at idx (19*95)//100 = 18 -> 19000 (wait: idx 18 of 0..19)
        # Put 2 slow values (180000, 200000) so idx 18 == 180000 -> anomaly!
        # /err: 5 reqs, 2 are 500 -> err_bps = 4000 -> anomaly!
        lines = []
        for i in range(10):
            lines.append(f"t GET /ok 200 {100 + i * 10}\n")
        for i in range(18):
            lines.append(f"t GET /slow 200 {1000 + i * 100}\n")
        lines.append("t GET /slow 200 180000\n")
        lines.append("t GET /slow 200 200000\n")
        for st in [200, 200, 200, 500, 503]:
            lines.append(f"t POST /err {st} 500\n")
        p1.write_text("".join(lines))

        r = subprocess.run(cmd + [str(p1)], capture_output=True, text=True, timeout=10)
        assert r.returncode == 0, f"Small failed: {r.stderr}"
        got = json.loads(r.stdout)
        want = {
            "total_lines": 35,
            "anomalies": [
                {"route": "/slow", "count": 20, "err_bps": 0, "p95_us": 180000},
                {"route": "/err", "count": 5, "err_bps": 4000, "p95_us": 500},
            ],
        }
        assert got == want, f"got={got}\nwant={want}"

        # Stress test: 120,000 log lines across 100 routes (5 anomalous)
        p2 = Path(td) / "stress.log"
        slines = []
        for i in range(120_000):
            rt = i % 100
            seq = i // 100
            if rt < 3:
                status = 500 if (seq % 4 == 0) else 200  # 25% 5xx -> 2500 bps
                lat = 2000 + (seq % 5000)
            elif rt < 5:
                status = 200
                lat = 180000 + (seq % 20000) if (seq % 10 == 0) else 5000  # 10% slow -> p95 >= 180k
            else:
                status = 200
                lat = 500 + (seq % 10000)
            slines.append(f"2026-12-30T00:00:00Z GET /svc/r_{rt:03d} {status} {lat}\n")
        p2.write_text("".join(slines))

        t0 = time.perf_counter()
        rs = subprocess.run(cmd + [str(p2)], capture_output=True, text=True, timeout=30)
        stress_ms = (time.perf_counter() - t0) * 1000.0
        assert rs.returncode == 0, f"Stress failed: {rs.stderr}"
        sgot = json.loads(rs.stdout)
        assert sgot["total_lines"] == 120_000
        assert len(sgot["anomalies"]) == 5, sgot
        return {"stress_ms": round(stress_ms, 1)}
