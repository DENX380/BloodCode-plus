# Task t02_kv_wal

Build a persistent WAL-backed key-value store CLI:
`<bin> <wal_path> <op> [args...]`
Operations:
- `put <key> <val>`: append `P\t<key>\t<val>\n` to `<wal_path>`, print `OK`.
- `del <key>`: append `D\t<key>\n` to `<wal_path>`, print `OK`.
- `get <key>`: replay WAL, print `<val>\n` and exit 0 if present, or exit 1 if missing/deleted.
- `compact`: rewrite `<wal_path>` containing only live keys sorted by key (`P\t<key>\t<val>\n`), print `OK`.
- `stats`: print `{"live":N,"records":M}` where `live` is live key count and `records` is total WAL line count.
