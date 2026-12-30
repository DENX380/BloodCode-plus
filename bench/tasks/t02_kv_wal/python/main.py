import json, os, sys

wal = sys.argv[1]
op = sys.argv[2]

def replay():
    kv = {}
    recs = 0
    if not os.path.exists(wal):
        return kv, 0
    with open(wal, "r") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            recs += 1
            parts = line.split("\t")
            if parts[0] == "P" and len(parts) == 3:
                kv[parts[1]] = parts[2]
            elif parts[0] == "D" and len(parts) == 2:
                kv.pop(parts[1], None)
    return kv, recs

if op == "put":
    with open(wal, "a") as f:
        f.write(f"P\t{sys.argv[3]}\t{sys.argv[4]}\n")
    print("OK")
elif op == "del":
    with open(wal, "a") as f:
        f.write(f"D\t{sys.argv[3]}\n")
    print("OK")
elif op == "get":
    kv, _ = replay()
    k = sys.argv[3]
    if k not in kv:
        sys.exit(1)
    print(kv[k])
elif op == "stats":
    kv, recs = replay()
    print(json.dumps({"live": len(kv), "records": recs}, separators=(",", ":")))
elif op == "compact":
    kv, _ = replay()
    tmp = wal + ".tmp"
    with open(tmp, "w") as f:
        for k in sorted(kv):
            f.write(f"P\t{k}\t{kv[k]}\n")
    os.replace(tmp, wal)
    print("OK")
else:
    sys.exit(1)
