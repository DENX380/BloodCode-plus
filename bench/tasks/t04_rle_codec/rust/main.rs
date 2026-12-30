use std::env;
use std::io::{self, Read, Write};
use std::process;

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 { process::exit(1); }
    let mut data = Vec::new();
    io::stdin().read_to_end(&mut data).unwrap_or_else(|_| process::exit(1));
    let mut out = Vec::new();
    match args[1].as_str() {
        "encode" => {
            out.reserve(data.len() / 2 + 16);
            let n = data.len();
            let mut i = 0;
            while i < n {
                let b = data[i];
                let mut run = 1usize;
                while i + run < n && data[i + run] == b && run < 255 {
                    run += 1;
                }
                out.push(run as u8);
                out.push(b);
                i += run;
            }
        }
        "decode" => {
            if data.len() % 2 != 0 { process::exit(1); }
            out.reserve(data.len() * 2);
            let mut i = 0;
            while i < data.len() {
                let cnt = data[i] as usize;
                if cnt == 0 { process::exit(1); }
                let b = data[i + 1];
                for _ in 0..cnt { out.push(b); }
                i += 2;
            }
        }
        _ => process::exit(1),
    }
    io::stdout().write_all(&out).unwrap_or_else(|_| process::exit(1));
}
