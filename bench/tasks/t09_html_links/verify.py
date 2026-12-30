import subprocess
import time

def verify(cmd: list[str]) -> dict:
    sample = (
        '<html><body><!-- <a href="/fake">skip</a> -->'
        '<div><a class="x" href="/a?k=1&amp;b=2"> Hello &amp; <b>World</b> </a>'
        '<a href="/b">Tag &lt;1&gt; &#39;ok&#39;</a>'
        '<a name="anchor">no href</a></div></body></html>'
    )
    want = [
        "/a?k=1&b=2\tHello & World",
        "/b\tTag <1> 'ok'",
    ]
    r = subprocess.run(cmd, input=sample, capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, f"Sample failed: {r.stderr}"
    got = r.stdout.strip().splitlines()
    assert got == want, f"Mismatch:\n got={got}\nwant={want}"

    # Stress: 25,000 links
    parts = ["<html><body>"]
    for i in range(25_000):
        if i % 5 == 0:
            parts.append(f"<!-- comment <a href=\"/no{i}\">no</a> -->")
        parts.append(f'<p><a class="btn" href="/item/{i}?x=1&amp;y={i%7}">Item &lt;{i}&gt; &amp; ok</a></p>')
    parts.append("</body></html>")
    big = "".join(parts)

    t0 = time.perf_counter()
    r2 = subprocess.run(cmd, input=big, capture_output=True, text=True, timeout=30)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.returncode == 0, f"Stress failed: {r2.stderr}"
    lines = r2.stdout.strip().splitlines()
    assert len(lines) == 25_000, f"Expected 25000 lines, got {len(lines)}"
    assert lines[0] == "/item/0?x=1&y=0\tItem <0> & ok"
    assert lines[-1] == "/item/24999?x=1&y=2\tItem <24999> & ok"
    return {"stress_ms": round(stress_ms, 1)}
