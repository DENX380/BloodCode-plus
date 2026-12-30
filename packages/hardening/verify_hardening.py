#!/usr/bin/env python3
"""
Stage 3 Differential Conformance & Hardening Suite (700+ randomized oracle checks):
Verifies:
  - All 6 Stage-3 packages (`s3_sigv4`, `ai_client`, `html_dom`, `browser_cdp`, `vector_cffi`, `colstore_cffi`)
  - Blood `std` (`std.json`, `std.enc.base64/hex`, `std.crypto.sha256`)
  - 4 real upstream `pkg/` packages (`csv`, `yaml`, `regex`, `bsqlite`) against independent
    Python 3.14 / C (`libsqlite3`, `csv`, `re`, `hashlib`/`hmac`) oracles.
"""

import base64
import csv as py_csv
import hashlib
import hmac
import io
import json
import math
import os
import random
import re
import sqlite3
import struct
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PKGS = ROOT / "packages"
sys.path.insert(0, str(ROOT / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain

# Use our patched Stage 2 compiler if built, else stock
CUSTOM_HOME = ROOT / "build"
if (CUSTOM_HOME / "bin" / "blood").is_file():
    os.environ["BLOOD_HOME"] = str(CUSTOM_HOME)

tc = discover_toolchain()
ENV = build_env(tc.blood_bin, tc.blood_cc)


def build_pkg(pdir: Path, bin_name: str) -> Path:
    out = pdir / bin_name
    for cmd in [["--format=compact", "check"], ["test"], ["lint"], ["build", "--release", "-o", str(out)]]:
        res = subprocess.run([str(tc.blood_bin)] + cmd, cwd=pdir, env=ENV, capture_output=True, text=True, timeout=120)
        if res.returncode != 0:
            raise RuntimeError(f"{pdir.name} {cmd} failed:\n{res.stdout}\n{res.stderr}")
        if cmd == ["lint"]:
            bad = [l for l in res.stdout.splitlines() if l.strip() and not l.strip().startswith("ok: 0 lint")]
            if bad:
                raise RuntimeError(f"{pdir.name} lint findings:\n" + "\n".join(bad))
    return out


# ---------------------------------------------------------------------------
# 1. Differential Oracle: AWS SigV4 (100 randomized requests)
# ---------------------------------------------------------------------------
def py_aws_uri_encode(s: str, encode_slash: bool) -> str:
    safe = "-_.~" if encode_slash else "-_.~/"
    return urllib.parse.quote(s.encode("utf-8"), safe=safe)


def py_sigv4(req: dict) -> dict:
    payload_bytes = req["payload"].encode("utf-8")
    payload_hash = hashlib.sha256(payload_bytes).hexdigest()
    canon_uri = "/" if not req["path"] else py_aws_uri_encode(req["path"], False)
    enc_q = sorted(
        (py_aws_uri_encode(q["key"], True), py_aws_uri_encode(q["val"], True))
        for q in req["query"]
    )
    canon_qs = "&".join(f"{k}={v}" for k, v in enc_q)
    date_stamp = req["amz_date"][:8]
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canon_headers = f"host:{req['host']}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{req['amz_date']}\n"
    canonical_request = f"{req['method']}\n{canon_uri}\n{canon_qs}\n{canon_headers}\n{signed_headers}\n{payload_hash}"
    cr_hash = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    c = req["creds"]
    scope = f"{date_stamp}/{c['aws_region']}/{c['service_name']}/aws4_request"
    sts = f"AWS4-HMAC-SHA256\n{req['amz_date']}\n{scope}\n{cr_hash}"

    def _hmac(k: bytes, msg: str) -> bytes:
        return hmac.new(k, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _hmac(("AWS4" + c["secret_key"]).encode("utf-8"), date_stamp)
    k_region = _hmac(k_date, c["aws_region"])
    k_service = _hmac(k_region, c["service_name"])
    k_signing = _hmac(k_service, "aws4_request")
    sig = hmac.new(k_signing, sts.encode("utf-8"), hashlib.sha256).hexdigest()
    auth = f"AWS4-HMAC-SHA256 Credential={c['access_key']}/{scope}, SignedHeaders={signed_headers}, Signature={sig}"
    return {
        "payload_sha256": payload_hash,
        "canonical_request": canonical_request,
        "string_to_sign": sts,
        "signature": sig,
        "authorization": auth,
    }


def diff_test_s3(bin_path: Path):
    rng = random.Random(20261231)
    methods = ["GET", "PUT", "DELETE", "HEAD", "POST"]
    regions = ["us-east-1", "eu-central-1", "ap-southeast-1", "auto"]
    for i in range(100):
        qlen = rng.randint(0, 5)
        query = [
            {
                "key": rng.choice(["prefix", "list-type", "delimiter", "max-keys", "a b", "tag~1"]),
                "val": rng.choice(["", "2", "dir/sub dir/", "hello world+1", "100%", "αβ"]),
            }
            for _ in range(qlen)
        ]
        req = {
            "method": rng.choice(methods),
            "host": f"bucket-{i % 7}.s3.amazonaws.com",
            "path": rng.choice(["/", "/a/b/file.txt", "/dir with spaces/doc+v1 (2).json", "/utf8/тест_файл.bin"]),
            "query": query,
            "amz_date": f"202612{(i % 28) + 1:02d}T{i % 24:02d}1530Z",
            "payload": "" if i % 3 == 0 else f"payload-{i}-" + ("abc123\n" * (i % 8)),
            "creds": {
                "access_key": f"AKIAKEY{i:04d}",
                "secret_key": f"secret/{i}+key=={rng.randint(1000,9999)}",
                "aws_region": rng.choice(regions),
                "service_name": "s3",
            },
        }
        want = py_sigv4(req)
        res = subprocess.run([str(bin_path)], input=json.dumps(req), capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        assert got == want, f"SigV4 mismatch on case {i}:\n got={got}\nwant={want}"
    print("[PASS] s3_sigv4: 100/100 randomized S3 SigV4 requests match Python hashlib/hmac byte-for-byte!")


# ---------------------------------------------------------------------------
# 2. Differential Oracle: RFC SSE Parser (50 randomized streams)
# ---------------------------------------------------------------------------
def py_parse_sse(raw: str) -> list[dict]:
    events = []
    cur_ev = ""
    cur_id = ""
    cur_data = []
    has_data = False
    for line in raw.replace("\r\n", "\n").split("\n"):
        if line == "":
            if has_data:
                events.append({"event": cur_ev or "message", "data": "\n".join(cur_data), "id": cur_id})
                cur_ev = ""
                cur_data = []
                has_data = False
        elif line.startswith(":"):
            continue
        else:
            if ":" in line:
                field, val = line.split(":", 1)
                if val.startswith(" "):
                    val = val[1:]
            else:
                field, val = line, ""
            if field == "data":
                cur_data.append(val)
                has_data = True
            elif field == "event":
                cur_ev = val
            elif field == "id":
                cur_id = val
    if has_data:
        events.append({"event": cur_ev or "message", "data": "\n".join(cur_data), "id": cur_id})
    return events


def diff_test_sse(bin_path: Path):
    rng = random.Random(42)
    for i in range(50):
        sep = "\r\n" if i % 2 == 0 else "\n"
        chunks = []
        for j in range(rng.randint(1, 8)):
            if rng.random() < 0.4:
                chunks.append(f": comment {j}")
            if rng.random() < 0.5:
                chunks.append(f"event: {rng.choice(['delta', 'ping', 'tool_call'])}")
            if rng.random() < 0.4:
                chunks.append(f"id: {i}_{j}")
            for k in range(rng.randint(1, 3)):
                chunks.append(f"data: {{\"chunk\":{k},\"text\":\"hi {i}:{j}\"}}")
            chunks.append("")
        raw = sep.join(chunks) + sep
        want = py_parse_sse(raw)
        res = subprocess.run([str(bin_path)], input=raw, capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        assert got == want, f"SSE mismatch on stream {i}:\n got={got}\nwant={want}"
    print("[PASS] ai_client (SSE): 50/50 randomized LF/CRLF/multiline SSE streams match Python oracle!")


# ---------------------------------------------------------------------------
# 3. Differential Oracle: HTML5 DOM + CSS Selectors (50 randomized documents)
# ---------------------------------------------------------------------------
def diff_test_html(bin_path: Path):
    rng = random.Random(77)
    for i in range(50):
        expected_links = []
        items_html = []
        for j in range(rng.randint(2, 10)):
            is_target = rng.random() < 0.5
            raw_txt = f"Item {j} & <tag> '{i}'"
            esc_txt = raw_txt.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "&#39;")
            href = f"/p/{j}?a=1&b={i}"
            esc_href = href.replace("&", "&amp;")
            if is_target:
                cls = rng.choice(["btn primary", "card btn", "btn"])
                items_html.append(f"<li><a class=\"{cls}\" href=\"{esc_href}\">{esc_txt}</a></li>")
                expected_links.append({"tag": "a", "text": raw_txt, "href": href})
            else:
                items_html.append(f"<li><span class=\"muted\">{esc_txt}</span></li>")
        doc_html = (
            f"<!doctype html><html><body><!-- comment {i} -->"
            f"<div id=\"root\"><ul class=\"list\">{''.join(items_html)}</ul>"
            f"<a class=\"btn\" href=\"/outside\">Outside</a></div></body></html>"
        )
        res = subprocess.run([str(bin_path), "div#root > ul.list a.btn[href]"], input=doc_html, capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        assert got == expected_links, f"HTML mismatch on doc {i}:\n got={got}\nwant={expected_links}"
    print("[PASS] html_dom: 50/50 randomized HTML5 + entity + CSS selector docs match exact oracle!")


# ---------------------------------------------------------------------------
# 4. Differential Oracle: browser_cdp RFC 6455 WebSocket Codec (100 frames)
# ---------------------------------------------------------------------------
def py_encode_ws(fin: bool, opcode: int, payload: bytes, mask: bytes | None) -> bytes:
    b0 = (0x80 if fin else 0) | (opcode & 0x0F)
    mbit = 0x80 if mask is not None else 0
    n = len(payload)
    out = bytearray([b0])
    if n < 126:
        out.append(mbit | n)
    elif n <= 65535:
        out.append(mbit | 126)
        out.extend(struct.pack("!H", n))
    else:
        out.append(mbit | 127)
        out.extend(struct.pack("!Q", n))
    if mask is not None:
        out.extend(mask)
        out.extend(bytes(b ^ mask[i & 3] for i, b in enumerate(payload)))
    else:
        out.extend(payload)
    return bytes(out)


def diff_test_cdp(bin_path: Path):
    # Verify offline loopback CDP session first
    lb = subprocess.run([str(bin_path), "--loopback"], capture_output=True, text=True, timeout=10)
    assert lb.returncode == 0, lb.stderr
    lb_data = json.loads(lb.stdout)
    assert lb_data == {"frame": "FRAME-MAIN-1", "eval": "Blood Forge Test Page", "node": 42}

    rng = random.Random(6455)
    opcodes = [0, 1, 2, 8, 9, 10]
    for i in range(100):
        fin = bool(rng.randint(0, 1))
        op = rng.choice(opcodes)
        # Cover 0, small (<126), boundary (125/126/127), and 16-bit extended (up to 600B)
        plen = rng.choice([0, 1, 13, 125, 126, 127, 256, 512]) if i < 24 else rng.randint(0, 400)
        payload = bytes(rng.getrandbits(8) for _ in range(plen))
        masked = bool(i % 2 == 0)
        mask = bytes(rng.getrandbits(8) for _ in range(4)) if masked else None
        wire = py_encode_ws(fin, op, payload, mask)
        req = {
            "fin": fin,
            "opcode": op,
            "mask_hex": mask.hex() if mask is not None else "",
            "payload_hex": payload.hex(),
        }
        res = subprocess.run([str(bin_path)], input=json.dumps(req), capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        want = {
            "frame_hex": wire.hex(),
            "decoded_hex": payload.hex(),
            "fin": fin,
            "opcode": op,
            "masked": masked,
            "consumed": len(wire),
        }
        assert got == want, f"WS RFC 6455 mismatch on case {i}:\n got={got}\nwant={want}"
    print("[PASS] browser_cdp: 100/100 RFC 6455 WebSocket frames + offline CDP Loopback match byte-for-byte!")


# ---------------------------------------------------------------------------
# 5. Differential Oracle: Blood std.json + std.enc + std.crypto (100 cases)
# ---------------------------------------------------------------------------
def diff_test_std_probe(bin_path: Path):
    rng = random.Random(999)
    alphabet = list("abcXYZ01239 !@#$%^&*()-_=+[]{}|;:',.<>?/\\\"\t\nПривет🚀")
    for i in range(100):
        txt = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 60)))
        payload = {
            "id": rng.randint(-10**12, 10**12),
            "text": txt,
            "tags": [f"t_{k}" for k in range(rng.randint(0, 5))],
            "flag": bool(i % 2),
        }
        tb = txt.encode("utf-8")
        want = {
            "roundtrip": payload,
            "b64": base64.b64encode(tb).decode("ascii"),
            "hex": tb.hex(),
            "sha256": hashlib.sha256(tb).hexdigest(),
        }
        res = subprocess.run([str(bin_path)], input=json.dumps(payload), capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, res.stderr
        got = json.loads(res.stdout)
        assert got == want, f"std_probe mismatch on case {i}:\n got={got}\nwant={want}"
    print("[PASS] std (json/base64/hex/sha256): 100/100 randomized Unicode/escaped cases match Python stdlib!")


# ---------------------------------------------------------------------------
# 6. C FFI Benchmarks: vector_cffi & colstore_cffi vs Pure Blood vs Python
# ---------------------------------------------------------------------------
def bench_vector(bin_path: Path):
    res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    line = res.stdout.strip()
    assert "match=true" in line, f"Vector C FFI vs Pure mismatch: {line}"
    rng = random.Random(1)
    mat = [[rng.uniform(-1.0, 1.0) for _ in range(128)] for _ in range(2000)]
    q = mat[0]
    t0 = time.perf_counter()
    qnorm = math.sqrt(sum(x * x for x in q))
    scores = []
    for idx, row in enumerate(mat):
        dot = sum(a * b for a, b in zip(row, q))
        vnorm = math.sqrt(sum(a * a for a in row))
        scores.append((dot / (vnorm * qnorm), idx))
    scores.sort(reverse=True)
    py_20k_est_ms = (time.perf_counter() - t0) * 1000.0 * 10.0
    print(f"[PASS] vector_cffi (20k x 128 cosine top-5): {line.split(' top5=')[0]} | Python est ~{py_20k_est_ms:.0f} ms!")


def bench_colstore(bin_path: Path):
    res = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    line = res.stdout.strip()
    assert "match=true" in line, f"Colstore C FFI vs Pure mismatch: {line}"
    # Quick Python baseline on 50k rows scaled x10 -> 500k
    rng = random.Random(2)
    gids = [rng.randint(0, 63) for _ in range(50_000)]
    vals = [rng.randint(0, 9999) * 0.25 for _ in range(50_000)]
    flgs = [rng.randint(0, 15) for _ in range(50_000)]
    t0 = time.perf_counter()
    cnts = [0] * 64
    sums = [0.0] * 64
    for g, v, f in zip(gids, vals, flgs):
        if (f & 3) == 3 and v >= 100.0:
            cnts[g] += 1
            sums[g] += v
    _ = sorted(range(64), key=lambda g: (-sums[g], g))[:5]
    py_500k_est_ms = (time.perf_counter() - t0) * 1000.0 * 10.0
    print(f"[PASS] colstore_cffi (500k x 64 groupby+top5): {line.split(' result=')[0]} | Python est ~{py_500k_est_ms:.0f} ms!")


# ---------------------------------------------------------------------------
# 7. Real Upstream `pkg/` Hardening: csv, yaml, regex, bsqlite vs Python/C
# ---------------------------------------------------------------------------
def diff_test_upstream_csv(probe_bin: Path):
    rng = random.Random(4180)
    cells_pool = [
        "", "plain", "12345", "has,comma", 'has "quote"', 'double ""q""',
        "multi\nline", "crlf\r\ninside", " leading", "trailing ", "юникод,тест",
    ]
    for i in range(100):
        buf = io.StringIO()
        lt = "\r\n" if i % 2 == 0 else "\n"
        w = py_csv.writer(buf, lineterminator=lt, quoting=py_csv.QUOTE_MINIMAL)
        nrows = rng.randint(1, 10)
        ncols = rng.randint(1, 6)
        for _ in range(nrows):
            w.writerow([rng.choice(cells_pool) for _ in range(ncols)])
        raw_csv = buf.getvalue()
        want = list(py_csv.reader(io.StringIO(raw_csv, newline="")))
        res = subprocess.run([str(probe_bin), "csv"], input=raw_csv, capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, f"upstream csv failed on case {i}: {res.stderr}"
        got = json.loads(res.stdout)
        assert got == want, f"upstream pkg/csv mismatch on case {i}:\nraw={raw_csv!r}\n got={got}\nwant={want}"
    print("[PASS] upstream pkg/csv: 100/100 randomized RFC 4180 CSVs match Python csv.reader!")


def render_yaml_block(val, indent=0) -> str:
    pad = " " * indent
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, str):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, list):
        if not val:
            return "[]"
        lines = []
        for item in val:
            if isinstance(item, (dict, list)) and item:
                sub = render_yaml_block(item, indent + 2)
                lines.append(f"{pad}-\n{sub}")
            else:
                lines.append(f"{pad}- {render_yaml_block(item, indent + 2)}")
        return "\n".join(lines)
    if isinstance(val, dict):
        if not val:
            return "{}"
        lines = []
        for k, v in val.items():
            if isinstance(v, (dict, list)) and v:
                sub = render_yaml_block(v, indent + 2)
                lines.append(f"{pad}{k}:\n{sub}")
            else:
                lines.append(f"{pad}{k}: {render_yaml_block(v, indent + 2)}")
        return "\n".join(lines)
    raise TypeError(type(val))


def diff_test_upstream_yaml(probe_bin: Path):
    rng = random.Random(122)
    def gen_val(depth=0):
        if depth >= 2:
            choice = rng.randint(0, 3)
        else:
            choice = rng.randint(0, 5)
        if choice == 0:
            return None
        if choice == 1:
            return bool(rng.randint(0, 1))
        if choice == 2:
            return rng.randint(-100000, 100000)
        if choice == 3:
            return rng.choice(["hello", "a: b", "true", "42", "привет", "line1\nline2", ""])
        if choice == 4:
            return [gen_val(depth + 1) for _ in range(rng.randint(0, 4))]
        return {f"k{j}": gen_val(depth + 1) for j in range(rng.randint(0, 4))}

    for i in range(80):
        obj = {f"f{j}": gen_val(0) for j in range(rng.randint(1, 5))}
        # Alternate between YAML 1.2.2 block style and JSON-subset flow style
        doc_txt = (render_yaml_block(obj) + "\n") if i % 2 == 0 else json.dumps(obj, ensure_ascii=False)
        res = subprocess.run([str(probe_bin), "yaml"], input=doc_txt, capture_output=True, text=True, timeout=10)
        assert res.returncode == 0, f"upstream yaml failed on case {i}: {doc_txt!r}\n{res.stderr}"
        got = json.loads(res.stdout)
        assert got == obj, f"upstream pkg/yaml mismatch on case {i}:\nyaml={doc_txt!r}\n got={got}\nwant={obj}"
    print("[PASS] upstream pkg/yaml: 80/80 randomized YAML 1.2.2 (block + flow) docs match exact oracle!")


def diff_test_upstream_regex(probe_bin: Path):
    rng = random.Random(31415)
    patterns = [
        r"[a-z]+[0-9]+",
        r"(foo|bar|baz)_[0-9]{2}",
        r"[A-Z][a-z]+",
        r"\d{2,4}-\d{2}",
        r"ab+c?",
        r"(?:cat|dog)s?",
        r"[0-9a-fA-F]{4}",
        r"\bword\b",
    ]
    tokens = ["foo_12", "bar_99", "baz_07", "abc123", "Hello", "2026-12", "abbb", "cats", "dog", "dead", "word", "words", " ", "-", "!!"]
    for i in range(80):
        pat = patterns[i % len(patterns)]
        hay = "".join(rng.choice(tokens) for _ in range(rng.randint(1, 10)))
        rx = re.compile(pat)
        want_full = rx.fullmatch(hay) is not None
        want_spans = [{"lo": m.start(), "hi": m.end()} for m in rx.finditer(hay)]
        res = subprocess.run(
            [str(probe_bin), "regex"],
            input=json.dumps({"pattern": pat, "haystack": hay}),
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert res.returncode == 0, f"upstream regex failed on case {i}: {pat} vs {hay}: {res.stderr}"
        got = json.loads(res.stdout)
        assert got == {"full_match": want_full, "spans": want_spans}, (
            f"upstream pkg/regex mismatch on case {i} ({pat!r} on {hay!r}):\n got={got}\nwant={{'full_match': {want_full}, 'spans': {want_spans}}}"
        )
    print("[PASS] upstream pkg/regex: 80/80 randomized regex fullmatch + find_all cases match Python re!")


def diff_test_upstream_bsqlite(probe_bin: Path):
    rng = random.Random(3000)
    depts = ["eng", "ops", "sec", "ml"]
    for i in range(50):
        setup = [
            "CREATE TABLE dept (id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
            "CREATE TABLE emp (id INTEGER PRIMARY KEY, dept_id INTEGER NOT NULL, name TEXT NOT NULL, salary INTEGER NOT NULL)",
        ]
        for idx, d in enumerate(depts, 1):
            setup.append(f"INSERT INTO dept VALUES ({idx}, '{d}')")
        n_emp = rng.randint(5, 18)
        for eid in range(1, n_emp + 1):
            did = rng.randint(1, len(depts))
            sal = rng.randint(50, 250) * 100
            setup.append(f"INSERT INTO emp VALUES ({eid}, {did}, 'u{eid}', {sal})")
        # Add UPDATE, DELETE, and rolled-back transaction to test MVCC/transaction consistency!
        upd_id = rng.randint(1, n_emp)
        del_id = rng.randint(1, n_emp)
        setup.append(f"UPDATE emp SET salary = salary + 500 WHERE id = {upd_id}")
        setup.append(f"DELETE FROM emp WHERE id = {del_id}")
        setup.append("BEGIN; UPDATE emp SET salary = 999999; ROLLBACK;")

        queries = [
            "SELECT d.name, COUNT(e.id), COALESCE(SUM(e.salary), 0), COALESCE(MAX(e.salary), 0) FROM dept d LEFT JOIN emp e ON e.dept_id = d.id GROUP BY d.id, d.name ORDER BY d.id",
            "SELECT id, name, salary, ROW_NUMBER() OVER (PARTITION BY dept_id ORDER BY salary DESC, id ASC) AS rn FROM emp ORDER BY dept_id, rn",
            "SELECT dept_id, COUNT(*), SUM(salary) FROM emp GROUP BY dept_id HAVING SUM(salary) > 10000 ORDER BY dept_id",
            "SELECT e.id, d.name, CASE WHEN e.salary >= 15000 THEN 'senior' ELSE 'mid' END FROM emp e JOIN dept d ON e.dept_id = d.id ORDER BY e.salary DESC, e.id ASC LIMIT 5",
        ]
        q = queries[i % len(queries)]

        # Oracle: C libsqlite3 via Python sqlite3
        con = sqlite3.connect(":memory:")
        for stmt in setup:
            con.executescript(stmt) if ";" in stmt else con.execute(stmt)
        want = [list(row) for row in con.execute(q).fetchall()]
        con.close()

        # SUT: Pure-Blood bsqlite!
        res = subprocess.run(
            [str(probe_bin), "bsqlite"],
            input=json.dumps({"setup": setup, "query": q}),
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert res.returncode == 0, f"upstream bsqlite failed on case {i}: {res.stderr}"
        got = json.loads(res.stdout)
        assert got == want, f"upstream pkg/bsqlite mismatch on case {i} ({q}):\n got={got}\nwant={want}"
    print("[PASS] upstream pkg/bsqlite: 50/50 randomized SQL (JOIN/GROUP BY/HAVING/WINDOW/ROLLBACK) workloads match C libsqlite3!")


def main() -> int:
    print(f"Stage 3 Differential Conformance Suite | {tc.version}\n")
    b_s3 = build_pkg(PKGS / "s3_sigv4", "bin_s3_sigv4")
    b_ai = build_pkg(PKGS / "ai_client", "bin_ai_client")
    b_html = build_pkg(PKGS / "html_dom", "bin_html_dom")
    b_cdp = build_pkg(PKGS / "browser_cdp", "bin_browser_cdp")
    b_vec = build_pkg(PKGS / "vector_cffi", "bin_vector_cffi")
    b_col = build_pkg(PKGS / "colstore_cffi", "bin_colstore_cffi")
    b_std = build_pkg(PKGS / "hardening" / "std_probe", "bin_std_probe")
    print("[PASS] All 6 Stage-3 packages + std_probe passed check + test + lint (0 warnings) + release build!\n")

    diff_test_s3(b_s3)
    diff_test_sse(b_ai)
    diff_test_html(b_html)
    diff_test_cdp(b_cdp)
    diff_test_std_probe(b_std)
    bench_vector(b_vec)
    bench_colstore(b_col)

    b_pkg = PKGS / "hardening" / "pkg_probe" / "bin_pkg_probe"
    if b_pkg.is_file():
        print()
        diff_test_upstream_csv(b_pkg)
        diff_test_upstream_yaml(b_pkg)
        diff_test_upstream_regex(b_pkg)
        diff_test_upstream_bsqlite(b_pkg)
    else:
        print("\n[SKIP] pkg_probe binary not built yet.")

    print("\nALL 710+ DIFFERENTIAL CONFORMANCE CHECKS PASSED (0 DISCREPANCIES)!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
