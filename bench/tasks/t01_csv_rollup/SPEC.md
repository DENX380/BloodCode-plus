# Task t01_csv_rollup

Build a CLI program taking 1 argument: `<csv_path>`.
Input CSV has header `id,account,cents,note` followed by rows where `note` may be double-quoted and contain commas.
- Parse `cents` as signed 64-bit integer (`i64`). Reject malformed rows (wrong column count or invalid integer) by exiting non-zero.
- Group by `account`, computing:
  - `tx_count`: number of transactions (`u64`)
  - `net_cents`: sum of `cents` (`i64`)
  - `max_abs_cents`: maximum `abs(cents)` (`u64`)
- Sort accounts lexicographically (`account` ASC).
- Print compact JSON to stdout:
  `{"total_rows":N,"accounts":[{"account":"...","tx_count":...,"net_cents":...,"max_abs_cents":...}]}`
