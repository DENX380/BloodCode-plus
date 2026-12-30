import json
import subprocess
import tempfile
import time
from pathlib import Path

def verify(cmd: list[str]) -> dict:
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        # 1. Edge cases: quoted notes with commas, negative values, ordering
        f1 = td_p / "sample.csv"
        f1.write_text(
            'id,account,cents,note\n'
            '1,bob,500,"coffee, pastry"\n'
            '2,alice,-1200,"refund, partial"\n'
            '3,alice,3000,salary\n'
            '4,bob,-750,"lunch, team"\n'
        )
        r = subprocess.run(cmd + [str(f1)], capture_output=True, text=True, timeout=10)
        assert r.returncode == 0, f"Sample failed: {r.stderr}"
        got = json.loads(r.stdout)
        want = {
            "total_rows": 4,
            "accounts": [
                {"account": "alice", "tx_count": 2, "net_cents": 1800, "max_abs_cents": 3000},
                {"account": "bob", "tx_count": 2, "net_cents": -250, "max_abs_cents": 750},
            ],
        }
        assert got == want, f"Mismatch:\n got={got}\nwant={want}"

        # 2. Malformed row must exit non-zero
        f_bad = td_p / "bad.csv"
        f_bad.write_text("id,account,cents,note\n1,alice,not_an_int,ok\n")
        r_bad = subprocess.run(cmd + [str(f_bad)], capture_output=True, text=True, timeout=10)
        assert r_bad.returncode != 0, "Expected non-zero exit on malformed integer"

        # 3. Stress test: 100,000 rows
        f_big = td_p / "big.csv"
        lines = ["id,account,cents,note\n"]
        for i in range(100_000):
            acct = f"acct_{i % 50:02d}"
            cents = ((i * 37) % 10000) - 4000
            lines.append(f'{i},{acct},{cents},"item {i}, cat {i % 7}"\n')
        f_big.write_text("".join(lines))

        t0 = time.perf_counter()
        r_big = subprocess.run(cmd + [str(f_big)], capture_output=True, text=True, timeout=30)
        stress_ms = (time.perf_counter() - t0) * 1000.0
        assert r_big.returncode == 0, f"Stress failed: {r_big.stderr}"
        big_got = json.loads(r_big.stdout)
        assert big_got["total_rows"] == 100_000
        assert len(big_got["accounts"]) == 50
        assert big_got["accounts"][0]["account"] == "acct_00"
        return {"stress_ms": round(stress_ms, 1)}
