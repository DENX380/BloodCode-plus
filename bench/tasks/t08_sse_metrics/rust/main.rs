use std::collections::BTreeMap;
use std::io::{self, Read, Write};

fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let mut stats: BTreeMap<String, (u64, u64)> = BTreeMap::new();
    let mut cur_ev = String::new();
    let mut data_bytes: u64 = 0;
    let mut data_lines: u64 = 0;

    let flush = |stats: &mut BTreeMap<String, (u64, u64)>, ev: &mut String, db: &mut u64, dl: &mut u64| {
        if *dl > 0 {
            let key = if ev.is_empty() { "message".to_string() } else { std::mem::take(ev) };
            let entry = stats.entry(key).or_insert((0, 0));
            entry.0 += 1;
            entry.1 += *db + (*dl - 1);
            *db = 0;
            *dl = 0;
        }
    };

    for raw_line in raw.split('\n') {
        let line = raw_line.strip_suffix('\r').unwrap_or(raw_line);
        if line.is_empty() {
            flush(&mut stats, &mut cur_ev, &mut data_bytes, &mut data_lines);
        } else if line.starts_with(':') {
            continue;
        } else {
            let (k, v) = match line.split_once(':') {
                Some((k, rest)) => (k, rest.strip_prefix(' ').unwrap_or(rest)),
                None => (line, ""),
            };
            if k == "data" {
                data_bytes += v.len() as u64;
                data_lines += 1;
            } else if k == "event" {
                cur_ev.clear();
                cur_ev.push_str(v);
            }
        }
    }
    flush(&mut stats, &mut cur_ev, &mut data_bytes, &mut data_lines);

    let mut out = String::new();
    for (k, (c, b)) in stats {
        out.push_str(&format!("{k} {c} {b}\n"));
    }
    io::stdout().write_all(out.as_bytes()).unwrap();
}
