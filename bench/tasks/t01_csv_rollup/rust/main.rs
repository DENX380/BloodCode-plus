use std::collections::HashMap;
use std::env;
use std::fmt::Write;
use std::fs;
use std::process;

struct Acc {
    tx_count: u64,
    net_cents: i64,
    max_abs_cents: u64,
}

fn find_byte(d: &[u8], from: usize, to: usize, b: u8) -> usize {
    let mut i = from;
    while i < to {
        if d[i] == b { return i; }
        i += 1;
    }
    to
}

fn parse_i64(d: &[u8]) -> Option<i64> {
    std::str::from_utf8(d).ok()?.parse::<i64>().ok()
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 { process::exit(1); }
    let data = fs::read(&args[1]).unwrap_or_else(|_| process::exit(1));
    let mut stats: HashMap<Vec<u8>, Acc> = HashMap::with_capacity(64);
    let mut total: u64 = 0;
    let n = data.len();
    let mut at = if n > 0 { find_byte(&data, 0, n, b'\n') + 1 } else { 0 };
    while at < n {
        let nl = find_byte(&data, at, n, b'\n');
        let end = if nl > at && data[nl - 1] == b'\r' { nl - 1 } else { nl };
        if end > at {
            let c1 = find_byte(&data, at, end, b',');
            if c1 >= end { process::exit(1); }
            let c2 = find_byte(&data, c1 + 1, end, b',');
            if c2 >= end { process::exit(1); }
            let c3 = find_byte(&data, c2 + 1, end, b',');
            if c3 >= end { process::exit(1); }
            let acct = &data[c1 + 1..c2];
            let cents = parse_i64(&data[c2 + 1..c3]).unwrap_or_else(|| process::exit(1));
            let mag = cents.unsigned_abs();
            total += 1;
            if let Some(a) = stats.get_mut(acct) {
                a.tx_count += 1;
                a.net_cents += cents;
                if mag > a.max_abs_cents { a.max_abs_cents = mag; }
            } else {
                stats.insert(acct.to_vec(), Acc { tx_count: 1, net_cents: cents, max_abs_cents: mag });
            }
        }
        at = nl + 1;
    }
    let mut rows: Vec<(String, Acc)> = stats
        .into_iter()
        .map(|(k, v)| (String::from_utf8(k).unwrap_or_else(|_| process::exit(1)), v))
        .collect();
    rows.sort_by(|a, b| a.0.cmp(&b.0));
    let mut out = String::with_capacity(2048);
    let _ = write!(out, "{{\"total_rows\":{},\"accounts\":[", total);
    for (i, (k, a)) in rows.iter().enumerate() {
        if i > 0 { out.push(','); }
        let _ = write!(
            out,
            "{{\"account\":\"{}\",\"tx_count\":{},\"net_cents\":{},\"max_abs_cents\":{}}}",
            k, a.tx_count, a.net_cents, a.max_abs_cents
        );
    }
    out.push_str("]}");
    println!("{}", out);
}
