use std::collections::HashMap;
use std::io::{self, Read, Write};
use std::process;

fn is_alpha(b: u8) -> bool { b.is_ascii_alphabetic() || b == b'_' }
fn is_alnum(b: u8) -> bool { b.is_ascii_alphanumeric() || b == b'_' }

struct Parser<'a> {
    s: &'a [u8],
    pos: usize,
    env: HashMap<String, i64>,
}

impl<'a> Parser<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.s.len() && matches!(self.s[self.pos], b' ' | b'\t' | b'\r') {
            self.pos += 1;
        }
    }
    fn parse_expr(&mut self) -> Result<i64, ()> {
        let mut acc = self.parse_term()?;
        loop {
            self.skip_ws();
            if self.pos < self.s.len() && self.s[self.pos] == b'+' {
                self.pos += 1;
                acc += self.parse_term()?;
            } else if self.pos < self.s.len() && self.s[self.pos] == b'-' {
                self.pos += 1;
                acc -= self.parse_term()?;
            } else {
                break;
            }
        }
        Ok(acc)
    }
    fn parse_term(&mut self) -> Result<i64, ()> {
        let mut acc = self.parse_unary()?;
        loop {
            self.skip_ws();
            if self.pos < self.s.len() && self.s[self.pos] == b'*' {
                self.pos += 1;
                acc *= self.parse_unary()?;
            } else if self.pos < self.s.len() && self.s[self.pos] == b'/' {
                self.pos += 1;
                let rhs = self.parse_unary()?;
                if rhs == 0 { return Err(()); }
                acc /= rhs;
            } else {
                break;
            }
        }
        Ok(acc)
    }
    fn parse_unary(&mut self) -> Result<i64, ()> {
        self.skip_ws();
        if self.pos < self.s.len() && self.s[self.pos] == b'-' {
            self.pos += 1;
            return Ok(-self.parse_unary()?);
        }
        self.parse_primary()
    }
    fn parse_primary(&mut self) -> Result<i64, ()> {
        self.skip_ws();
        if self.pos >= self.s.len() { return Err(()); }
        let b = self.s[self.pos];
        if b == b'(' {
            self.pos += 1;
            let v = self.parse_expr()?;
            self.skip_ws();
            if self.pos >= self.s.len() || self.s[self.pos] != b')' { return Err(()); }
            self.pos += 1;
            return Ok(v);
        }
        if b.is_ascii_digit() {
            let mut v: i64 = 0;
            while self.pos < self.s.len() && self.s[self.pos].is_ascii_digit() {
                v = v * 10 + (self.s[self.pos] - b'0') as i64;
                self.pos += 1;
            }
            return Ok(v);
        }
        if is_alpha(b) {
            let st = self.pos;
            while self.pos < self.s.len() && is_alnum(self.s[self.pos]) { self.pos += 1; }
            let name = std::str::from_utf8(&self.s[st..self.pos]).map_err(|_| ())?;
            return self.env.get(name).copied().ok_or(());
        }
        Err(())
    }
}

fn eval_line(line: &[u8]) -> Result<i64, ()> {
    let mut p = Parser { s: line, pos: 0, env: HashMap::with_capacity(4) };
    loop {
        p.skip_ws();
        if p.pos + 3 < p.s.len() && &p.s[p.pos..p.pos + 3] == b"let" && !is_alnum(p.s[p.pos + 3]) {
            p.pos += 3;
            p.skip_ws();
            if p.pos >= p.s.len() || !is_alpha(p.s[p.pos]) { return Err(()); }
            let st = p.pos;
            while p.pos < p.s.len() && is_alnum(p.s[p.pos]) { p.pos += 1; }
            let name = std::str::from_utf8(&p.s[st..p.pos]).map_err(|_| ())?.to_string();
            p.skip_ws();
            if p.pos >= p.s.len() || p.s[p.pos] != b'=' { return Err(()); }
            p.pos += 1;
            let val = p.parse_expr()?;
            p.skip_ws();
            if p.pos >= p.s.len() || p.s[p.pos] != b';' { return Err(()); }
            p.pos += 1;
            p.env.insert(name, val);
        } else {
            break;
        }
    }
    let res = p.parse_expr()?;
    p.skip_ws();
    if p.pos != p.s.len() { return Err(()); }
    Ok(res)
}

fn main() {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input).unwrap_or_else(|_| process::exit(1));
    let mut out = String::with_capacity(4096);
    for line in input.split(|&b| b == b'\n') {
        let line = line.strip_suffix(b"\r").unwrap_or(line);
        if line.is_empty() { continue; }
        let v = eval_line(line).unwrap_or_else(|_| process::exit(1));
        out.push_str(&v.to_string());
        out.push('\n');
    }
    io::stdout().write_all(out.as_bytes()).unwrap_or_else(|_| process::exit(1));
}
