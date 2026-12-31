#!/usr/bin/env python3
"""End-to-end test suite for blood-agent-mcp v0.2.0 (JSON-RPC stdio + all 5 tools + 6-class autofix + surgical patch)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MCP_SCRIPT = Path(__file__).resolve().parent / "blood_agent_mcp.py"


def call_mcp_session(messages: list[dict]) -> list[dict]:
    payload = "".join(json.dumps(m) + "\n" for m in messages)
    res = subprocess.run(
        [sys.executable, str(MCP_SCRIPT)],
        input=payload,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert res.returncode == 0, f"MCP exited {res.returncode}: {res.stderr}"
    return [json.loads(line) for line in res.stdout.splitlines() if line.strip()]


def test_initialize_and_list():
    resps = call_mcp_session(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
    )
    assert len(resps) == 2
    assert resps[0]["result"]["serverInfo"]["name"] == "blood-agent-mcp"
    names = {t["name"] for t in resps[1]["result"]["tools"]}
    assert names == {"blood_context", "blood_lookup", "blood_check_fix", "blood_verify", "blood_patch_fn"}
    print("[PASS] MCP initialize + tools/list (5 tools, v0.2.0)")


def test_fuzzy_lookup():
    resps = call_mcp_session(
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "blood_lookup",
                    "arguments": {"query": "std.time.secs", "limit": 5},
                },
            }
        ]
    )
    data = json.loads(resps[0]["result"]["content"][0]["text"])
    assert data["indexed_symbols"] > 20000
    syms = [m["symbol"] for m in data["matches"]]
    assert "std.time.seconds" in syms, f"Expected std.time.seconds in {syms}"
    print(f"[PASS] blood_lookup fuzzy: 'std.time.secs' -> {syms[:3]} ({data['elapsed_ms']} ms, {data['indexed_symbols']} syms)")


def test_check_did_you_mean_and_autofix():
    tmp = Path(tempfile.mkdtemp(prefix="mcp_blood_test_"))
    try:
        (tmp / "package.blood").write_text(
            'Package {\n    name: "mcp_demo"\n    version: "0.1.0"\n    entry: "mcp_demo.main"\n}\n'
        )
        # 1. Test `unbound_name` -> automatic did_you_mean enrichment!
        (tmp / "main.blood").write_text(
            "namespace mcp_demo\n\n"
            "pub fn main() {\n"
            "    let _ = std.time.secs(10)\n"
            "}\n"
        )
        resps = call_mcp_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_check_fix",
                        "arguments": {"project_dir": str(tmp), "autofix": False},
                    },
                }
            ]
        )
        data = json.loads(resps[0]["result"]["content"][0]["text"])
        assert not data["ok"]
        d0 = data["diagnostics"][0]
        assert d0["code"] == "unbound_name"
        assert any("std.time.seconds" in s for s in d0.get("did_you_mean", [])), d0
        print(f"[PASS] blood_check_fix did_you_mean: {d0['did_you_mean'][:2]}")

        # 2. Test deterministic autofix for missing `needs { std.sys.Fs }` + missing `?`!
        (tmp / "main.blood").write_text(
            "namespace mcp_demo\n\n"
            "pub fn has_file(p: str) -> bool fails { std.sys.IoError } {\n"
            "    std.sys.Fs.exists(p)\n"
            "}\n\n"
            "pub fn main() needs { std.sys.Fs } fails { std.sys.IoError } {\n"
            "    let _ = has_file(\"/nonexistent\")?\n"
            "}\n\n"
            "test \"memfs check\" {\n"
            "    provide { std.sys.MemFs } {\n"
            "        assert !has_file(\"/nope\")?\n"
            "    }\n"
            "}\n"
        )
        resps = call_mcp_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_check_fix",
                        "arguments": {"project_dir": str(tmp), "autofix": True},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_check_fix",
                        "arguments": {"project_dir": str(tmp), "autofix": True},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_verify",
                        "arguments": {"project_dir": str(tmp), "mode": "fast"},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_context",
                        "arguments": {"project_dir": str(tmp)},
                    },
                },
            ]
        )
        fix1 = json.loads(resps[0]["result"]["content"][0]["text"])
        fix2 = json.loads(resps[1]["result"]["content"][0]["text"])
        ver = json.loads(resps[2]["result"]["content"][0]["text"])
        ctx = json.loads(resps[3]["result"]["content"][0]["text"])

        assert fix2["ok"], f"Expected autofix to heal project: fix1={fix1}, fix2={fix2}"
        assert ver["ok"], f"Expected verify to pass: {ver}"
        assert ctx["workspace_map"]["ok"]
        print(
            f"[PASS] blood_check_fix autofix healed missing `needs` + `?` automatically! "
            f"fixes={fix1['applied_fixes'] + fix2['applied_fixes']}"
        )
        print(
            f"[PASS] blood_verify + blood_context passed "
            f"(test={ver['test_elapsed_ms']} ms, map={ctx['workspace_map']['compression_pct']}% of src)"
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_patch_fn_and_6class_autofix():
    tmp = Path(tempfile.mkdtemp(prefix="mcp_patch_test_"))
    try:
        (tmp / "package.blood").write_text('Package {\n    name: "patch_demo"\n    version: "0.1.0"\n}\n')
        orig_src = (
            "namespace patch_demo\n\n"
            "pub struct Pair { a: u64, b: u64 }\n"
            "pub struct Tag { name: str }\n\n"
            "pub fn keep_unchanged(x: u64) -> u64 { x + 1 }\n\n"
            "pub fn make_tag(s: str) -> Tag {\n"
            "    Tag { name: s.clone() }\n"
            "}\n\n"
            "pub fn wait_five() -> std.time.Duration {\n"
            "    std.time.seconds(5)\n"
            "}\n"
        )
        (tmp / "main.blood").write_text(orig_src)

        # 1. Surgical function splice introducing `moved_read_param` + `unmarked_copy` on Pair -> autofix heals BOTH!
        resps = call_mcp_session(
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_patch_fn",
                        "arguments": {
                            "project_dir": str(tmp),
                            "file": "main.blood",
                            "fn_name": "make_tag",
                            "code": "pub fn make_tag(s: str) -> Tag {\n    Tag { name: s }\n}",
                            "autofix": True,
                        },
                    },
                },
                # 2. SEARCH/REPLACE patch introducing P1 typo `std.time.secs` -> autofix replaces with `std.time.seconds`!
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_patch_fn",
                        "arguments": {
                            "project_dir": str(tmp),
                            "patch": (
                                "<<<SEARCH main.blood\n"
                                "    std.time.seconds(5)\n"
                                "===\n"
                                "    std.time.secs(10)\n"
                                ">>>REPLACE"
                            ),
                            "autofix": True,
                        },
                    },
                },
                # 3. Unrecoverable syntax/type error -> must roll back atomically!
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "blood_patch_fn",
                        "arguments": {
                            "project_dir": str(tmp),
                            "file": "main.blood",
                            "fn_name": "keep_unchanged",
                            "code": "pub fn keep_unchanged(x: u64) -> u64 { \"definitely_wrong_type\" }",
                            "autofix": True,
                            "rollback_on_error": True,
                        },
                    },
                },
            ]
        )
        r1 = json.loads(resps[0]["result"]["content"][0]["text"])
        r2 = json.loads(resps[1]["result"]["content"][0]["text"])
        r3 = json.loads(resps[2]["result"]["content"][0]["text"])

        assert r1["ok"], f"fn splice + moved_read_param/unmarked_copy autofix failed: {r1}"
        assert any(".clone()" in f for f in r1["applied_fixes"]), r1
        assert any("@derive(Copy)" in f for f in r1["applied_fixes"]), r1
        assert r2["ok"], f"SEARCH/REPLACE + P1 unbound_name autofix failed: {r2}"
        assert any("std.time.seconds" in f for f in r2["applied_fixes"]), r2
        assert not r3["ok"] and r3["rolled_back"], f"Expected atomic rollback on broken patch: {r3}"
        final_src = (tmp / "main.blood").read_text("utf-8")
        assert "x + 1" in final_src and "std.time.seconds(10)" in final_src and "@derive(Copy)" in final_src
        print(
            f"[PASS] blood_patch_fn (fn splice + SEARCH/REPLACE + 6-class autofix + atomic rollback)! "
            f"r1_fixes={r1['applied_fixes']}, r2_fixes={r2['applied_fixes']}, patch_size={r1['output_vs_full_file_pct']}% of file"
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_initialize_and_list()
    test_fuzzy_lookup()
    test_check_did_you_mean_and_autofix()
    test_patch_fn_and_6class_autofix()
    print("\nALL MCP TESTS PASSED!")
