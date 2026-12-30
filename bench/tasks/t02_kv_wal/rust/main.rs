use std::collections::HashMap;
use std::env;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::process;

fn replay(path: &str) -> (HashMap<String, String>, u64) {
    let mut kv = HashMap::new();
    let Ok(data) = fs::read_to_string(path) else { return (kv, 0); };
    let mut recs: u64 = 0;
    for line in data.lines() {
        if line.is_empty() { continue; }
        recs += 1;
        let mut parts = line.split('\t');
        match parts.next() {
            Some("P") => {
                if let (Some(k), Some(v)) = (parts.next(), parts.next()) {
                    kv.insert(k.to_string(), v.to_string());
                }
            }
            Some("D") => {
                if let Some(k) = parts.next() { kv.remove(k); }
            }
            _ => {}
        }
    }
    (kv, recs)
}

fn append_line(path: &str, s: &str) {
    let mut f = OpenOptions::new().create(true).append(true).open(path).unwrap_or_else(|_| process::exit(1));
    f.write_all(s.as_bytes()).unwrap_or_else(|_| process::exit(1));
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 { process::exit(1); }
    let wal = &args[1];
    match args[2].as_str() {
        "put" => {
            append_line(wal, &format!("P\t{}\t{}\n", args[3], args[4]));
            println!("OK");
        }
        "del" => {
            append_line(wal, &format!("D\t{}\n", args[3]));
            println!("OK");
        }
        "get" => {
            let (kv, _) = replay(wal);
            match kv.get(&args[3]) {
                Some(v) => println!("{}", v),
                None => process::exit(1),
            }
        }
        "stats" => {
            let (kv, recs) = replay(wal);
            println!("{{\"live\":{},\"records\":{}}}", kv.len(), recs);
        }
        "compact" => {
            let (kv, _) = replay(wal);
            let mut keys: Vec<&String> = kv.keys().collect();
            keys.sort();
            let mut buf = String::with_capacity(kv.len() * 24);
            for k in keys {
                buf.push_str("P\t");
                buf.push_str(k);
                buf.push('\t');
                buf.push_str(&kv[k]);
                buf.push('\n');
            }
            let tmp = format!("{}.tmp", wal);
            fs::write(&tmp, buf.as_bytes()).unwrap_or_else(|_| process::exit(1));
            fs::rename(&tmp, wal).unwrap_or_else(|_| process::exit(1));
            println!("OK");
        }
        _ => process::exit(1),
    }
}
