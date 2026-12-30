import json, sys

routes = {}
total = 0
with open(sys.argv[1], "r") as f:
    for line in f:
        parts = line.split()
        if not parts:
            continue
        total += 1
        rt = parts[2]
        st = int(parts[3])
        lat = int(parts[4])
        rec = routes.get(rt)
        if rec is None:
            routes[rt] = [1 if st >= 500 else 0, [lat]]
        else:
            if st >= 500:
                rec[0] += 1
            rec[1].append(lat)

anoms = []
for rt, (errs, lats) in routes.items():
    lats.sort()
    cnt = len(lats)
    p95 = lats[((cnt - 1) * 95) // 100]
    ebps = (errs * 10000) // cnt
    if ebps >= 2000 or p95 >= 150000:
        anoms.append({"route": rt, "count": cnt, "err_bps": ebps, "p95_us": p95})

anoms.sort(key=lambda x: (-x["p95_us"], x["route"]))
print(json.dumps({"total_lines": total, "anomalies": anoms}, separators=(",", ":")))
