use std::io::{self, Read, Write};

fn decode_entities(s: &str) -> String {
    if !s.contains('&') { return s.to_string(); }
    let mut out = String::with_capacity(s.len());
    let mut i = 0;
    let b = s.as_bytes();
    while i < b.len() {
        if b[i] == b'&' {
            let rem = &s[i..];
            if rem.starts_with("&amp;") { out.push('&'); i += 5; }
            else if rem.starts_with("&lt;") { out.push('<'); i += 4; }
            else if rem.starts_with("&gt;") { out.push('>'); i += 4; }
            else if rem.starts_with("&quot;") { out.push('"'); i += 6; }
            else if rem.starts_with("&#39;") { out.push('\''); i += 5; }
            else { out.push('&'); i += 1; }
        } else {
            let next = s[i..].find('&').map(|p| i + p).unwrap_or(s.len());
            out.push_str(&s[i..next]);
            i = next;
        }
    }
    out
}

fn find_href(tag: &str) -> Option<String> {
    let idx = tag.find("href=\"")?;
    let rest = &tag[idx + 6..];
    let end = rest.find('"')?;
    Some(decode_entities(&rest[..end]))
}

fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let mut out = String::new();
    let mut i = 0;
    let mut in_a = false;
    let mut cur_href = String::new();
    let mut text_buf = String::new();

    while i < raw.len() {
        let lt = match raw[i..].find('<') {
            Some(off) => i + off,
            None => {
                if in_a { text_buf.push_str(&raw[i..]); }
                break;
            }
        };
        if in_a && lt > i {
            text_buf.push_str(&raw[i..lt]);
        }
        if raw[lt..].starts_with("<!--") {
            match raw[lt + 4..].find("-->") {
                Some(off) => { i = lt + 4 + off + 3; continue; }
                None => break,
            }
        }
        let gt = match raw[lt + 1..].find('>') {
            Some(off) => lt + 1 + off,
            None => break,
        };
        let inner = &raw[lt + 1..gt];
        let ib = inner.as_bytes();
        if ib.len() >= 2 && (ib[0] == b'a' || ib[0] == b'A') && (ib[1] == b' ' || ib[1] == b'\t') {
            if let Some(h) = find_href(inner) {
                in_a = true;
                cur_href = h;
                text_buf.clear();
            }
        } else if inner == "/a" || inner == "/A" {
            if in_a {
                let txt = decode_entities(text_buf.trim());
                out.push_str(&cur_href);
                out.push('\t');
                out.push_str(&txt);
                out.push('\n');
                in_a = false;
                text_buf.clear();
            }
        }
        i = gt + 1;
    }
    io::stdout().write_all(out.as_bytes()).unwrap();
}
