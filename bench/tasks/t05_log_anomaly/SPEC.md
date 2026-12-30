# Task t05_log_anomaly

Build an HTTP access-log anomaly detector CLI taking 1 argument: `<log_path>`.
Each line has space-separated fields: `<ts> <method> <route> <status> <latency_us>`.
- For each distinct `route`:
  - `count`: total requests (`u64`)
  - `err_5xx`: requests with `status >= 500` (`u64`)
  - `err_bps`: `(err_5xx * 10000) / count` (`u64`)
  - `p95_us`: exact 95th percentile latency from sorted latencies at index `((count - 1) * 95) / 100` (`u64`)
- A route is an anomaly if `err_bps >= 2000` OR `p95_us >= 150000`.
- Sort anomalies by `p95_us` DESC, tie-break `route` ASC.
- Output compact JSON:
  `{"total_lines":N,"anomalies":[{"route":"...","count":...,"err_bps":...,"p95_us":...}]}`
