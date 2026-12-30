import sys

def main():
    raw = sys.stdin.read()
    counts = {}
    nbytes = {}
    ev = ""
    data_bytes = 0
    data_lines = 0
    for line in raw.replace("\r\n", "\n").split("\n"):
        if line == "":
            if data_lines:
                name = ev or "message"
                counts[name] = counts.get(name, 0) + 1
                nbytes[name] = nbytes.get(name, 0) + data_bytes + (data_lines - 1)
                ev = ""
                data_bytes = 0
                data_lines = 0
        elif line.startswith(":"):
            continue
        else:
            if ":" in line:
                k, v = line.split(":", 1)
                if v.startswith(" "):
                    v = v[1:]
            else:
                k, v = line, ""
            if k == "data":
                data_bytes += len(v.encode("utf-8"))
                data_lines += 1
            elif k == "event":
                ev = v
    if data_lines:
        name = ev or "message"
        counts[name] = counts.get(name, 0) + 1
        nbytes[name] = nbytes.get(name, 0) + data_bytes + (data_lines - 1)
    out = [f"{k} {counts[k]} {nbytes[k]}\n" for k in sorted(counts)]
    sys.stdout.write("".join(out))

if __name__ == "__main__":
    main()
