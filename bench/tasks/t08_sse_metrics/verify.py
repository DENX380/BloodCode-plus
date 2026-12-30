import subprocess
import time

def py_sse_metrics(raw: str) -> list[str]:
    counts: dict[str, int] = {}
    nbytes: dict[str, int] = {}
    ev = ""
    data: list[str] = []
    has_data = False
    for line in raw.replace("\r\n", "\n").split("\n"):
        if line == "":
            if has_data:
                name = ev or "message"
                payload = "\n".join(data)
                counts[name] = counts.get(name, 0) + 1
                nbytes[name] = nbytes.get(name, 0) + len(payload.encode("utf-8"))
                ev = ""
                data = []
                has_data = False
        elif line.startswith(":"):
            continue
        else:
            if ":" in line:
                k, v = line.split(":", 1)
                if v.startswith(" "):
                    v = v[1:]
            else:
                k, v = line, ""
            if k == "event":
                ev = v
            elif k == "data":
                data.append(v)
                has_data = True
    if has_data:
        name = ev or "message"
        payload = "\n".join(data)
        counts[name] = counts.get(name, 0) + 1
        nbytes[name] = nbytes.get(name, 0) + len(payload.encode("utf-8"))
    return [f"{k} {counts[k]} {nbytes[k]}" for k in sorted(counts)]

def verify(cmd: list[str]) -> dict:
    sample = (
        ": keepalive\r\n"
        "event: delta\r\n"
        "data: hello\r\n"
        "data: world\r\n"
        "\r\n"
        "data: default_ev\n"
        "\n"
        "event: tool\n"
        "data: {\"id\":1}\n"
    )
    want = py_sse_metrics(sample)
    r = subprocess.run(cmd, input=sample, capture_output=True, text=True, timeout=15)
    assert r.returncode == 0, f"Sample failed: {r.stderr}"
    got = r.stdout.strip().splitlines()
    assert got == want, f"Mismatch:\n got={got}\nwant={want}"

    # Stress: 60,000 events
    ev_names = ["delta", "tool_call", "usage", "ping", ""]
    chunks = []
    for i in range(60_000):
        en = ev_names[i % len(ev_names)]
        if i % 4 == 0:
            chunks.append(": hb\n")
        if en:
            chunks.append(f"event: {en}\n")
        chunks.append(f"data: chunk_{i}_alpha\n")
        if i % 3 == 0:
            chunks.append(f"data: line2_{i}\n")
        chunks.append("\n")
    big = "".join(chunks)
    want_big = py_sse_metrics(big)

    t0 = time.perf_counter()
    r2 = subprocess.run(cmd, input=big, capture_output=True, text=True, timeout=30)
    stress_ms = (time.perf_counter() - t0) * 1000.0
    assert r2.returncode == 0, f"Stress failed: {r2.stderr}"
    got2 = r2.stdout.strip().splitlines()
    assert got2 == want_big, f"Stress mismatch:\n got={got2}\nwant={want_big}"
    return {"stress_ms": round(stress_ms, 1)}
