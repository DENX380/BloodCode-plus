import json
import subprocess
import tempfile
import time
from pathlib import Path

def verify(cmd: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as td:
        wal = Path(td) / "store.wal"
        def run(*args, expect_ok=True):
            r = subprocess.run(cmd + [str(wal)] + list(args), capture_output=True, text=True, timeout=10)
            if expect_ok:
                assert r.returncode == 0, f"cmd {args} failed: {r.stderr}"
            return r

        # Basic CRUD + overwrite + delete
        assert run("put", "alpha", "100").stdout.strip() == "OK"
        assert run("put", "beta", "200").stdout.strip() == "OK"
        assert run("put", "alpha", "150").stdout.strip() == "OK"
        assert run("get", "alpha").stdout.strip() == "150"
        assert run("del", "beta").stdout.strip() == "OK"
        assert run("get", "beta", expect_ok=False).returncode != 0
        assert json.loads(run("stats").stdout) == {"live": 1, "records": 4}

        # Compaction shrinks WAL and preserves live data
        assert run("compact").stdout.strip() == "OK"
        assert json.loads(run("stats").stdout) == {"live": 1, "records": 1}
        assert run("get", "alpha").stdout.strip() == "150"

        # Stress test: write 50,000 WAL records (500 live keys x 100 overwrites), replay + compact
        lines = []
        for r_i in range(100):
            for k in range(500):
                lines.append(f"P\tkey_{k:04d}\tval_{r_i}_{k}\n")
        wal.write_text("".join(lines))

        t0 = time.perf_counter()
        st = json.loads(run("stats").stdout)
        assert st == {"live": 500, "records": 50_000}, st
        assert run("compact").stdout.strip() == "OK"
        st2 = json.loads(run("stats").stdout)
        assert st2 == {"live": 500, "records": 500}, st2
        assert run("get", "key_0499").stdout.strip() == "val_99_499"
        stress_ms = (time.perf_counter() - t0) * 1000.0
        return {"stress_ms": round(stress_ms, 1)}
