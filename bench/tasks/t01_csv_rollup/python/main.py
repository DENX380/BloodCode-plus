import csv, json, sys

path = sys.argv[1]
stats = {}
total = 0
with open(path, "r", newline="") as f:
    reader = csv.reader(f)
    next(reader, None)
    for row in reader:
        if len(row) != 4:
            sys.exit(1)
        acct = row[1]
        try:
            cents = int(row[2])
        except ValueError:
            sys.exit(1)
        total += 1
        mag = abs(cents)
        st = stats.get(acct)
        if st is None:
            stats[acct] = [1, cents, mag]
        else:
            st[0] += 1
            st[1] += cents
            if mag > st[2]:
                st[2] = mag

accounts = [
    {"account": k, "tx_count": v[0], "net_cents": v[1], "max_abs_cents": v[2]}
    for k, v in sorted(stats.items())
]
print(json.dumps({"total_rows": total, "accounts": accounts}, separators=(",", ":")))
