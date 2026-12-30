use std::collections::HashMap;
use std::env;
use std::fmt::Write;
use std::fs;
use std::process;

struct RouteData {
    err_5xx: u64,
    lats: Vec<u64>,
}

fn find_byte(d: &[u8], from: usize, to: usize, b: u8) -> usize {
    let mut i = from;
    while i < to {
        if d[i] == b { return i; }
        i += 1;
    }
    to
}

fn parse_u64(d: &[u8]) -> u64 {
    let mut v: u64 = 0;
    for &b in d {
        if b.is_ascii_digit() { v = v * 10 + (b - b'0') as u64; }
    }
    v
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let data = fs::read(&args[1]).unwrap_or_else(|_| process::exit(1));
    let mut routes: HashMap<Vec<u8>, RouteData> = HashMap::with_capacity(256);
    let mut total: u64 = 0;
    let n = data.len();
    let mut at = 0usize;
    while at < n {
        let nl = find_byte(&data, at, n, b'\n');
        if nl > at {
            let s1 = find_byte(&data, at, nl, b' ');
            let s2 = find_byte(&data, s1 + 1, nl, b' ');
            let s3 = find_byte(&data, s2 + 1, nl, b' ');
            let s4 = find_byte(&data, s3 + 1, nl, b' ');
            let rt = &data[s2 + 1..s3];
            let st = parse_u64(&data[s3 + 1..s4]);
            let lat = parse_u64(&data[s4 + 1..nl]);
            let is_err: u64 = if st >= 500 { 1 } else { 0 };
            total += 1;
            if let Some(rd) = routes.get_mut(rt) {
                rd.err_5xx += is_err;
                rd.lats.push(lat);
            } else {
                routes.insert(rt.to_vec(), RouteData { err_5xx: is_err, lats: vec![lat] });
            }
        }
        at = nl + 1;
    }
    let mut anoms: Vec<(String, u64, u64, u64)> = Vec::new();
    for (k, mut rd) in routes {
        rd.lats.sort_unstable();
        let cnt = rd.lats.len() as u64;
        let p95 = rd.lats[(((cnt - 1) * 95) / 100) as usize];
        let ebps = (rd.err_5xx * 10000) / cnt;
        if ebps >= 2000 || p95 >= 150000 {
            anoms.push((String::from_utf8(k).unwrap_or_default(), cnt, ebps, p95));
        }
    }
    anoms.sort_by(|a, b| b.3.cmp(&a.3).then_with(|| a.0.cmp(&b.0)));
    let mut out = String::with_capacity(1024);
    let _ = write!(out, "{{\"total_lines\":{},\"anomalies\":[", total);
    for (i, (rt, cnt, ebps, p95)) in anoms.iter().enumerate() {
        if i > 0 { out.push(','); }
        let _ = write!(
            out,
            "{{\"route\":\"{}\",\"count\":{},\"err_bps\":{},\"p95_us\":{}}}",
            rt, cnt, ebps, p95
        );
    }
    out.push_str("]}");
    println!("{}", out);
}
