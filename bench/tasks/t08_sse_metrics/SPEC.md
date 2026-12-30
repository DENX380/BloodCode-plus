# t08_sse_metrics
Read a raw Server-Sent Events (SSE) stream from `stdin` (LF or CRLF line endings; comments starting with `:`; `event:`, `id:`, multiline `data:` fields).
Dispatch an event on each blank line (and at EOF if pending `data:` exists); default event name is `message`, multiple `data:` lines are joined with `\n`.
Output sorted `event_name count total_data_bytes` lines (one per distinct event name).
