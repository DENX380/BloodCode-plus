#!/usr/bin/env python3
"""End-to-end test suite for blood-agent-mcp (JSON-RPC stdio + all 4 tools + autofix)."""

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
    assert names == {"blood_context", "blood_lookup", "blood_check_fix", "blood_verify"}
    print("[PASS] MCP initialize + tools/list")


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


if __name__ == "__main__":
    test_initialize_and_list()
    test_fuzzy_lookup()
    test_check_did_you_mean_and_autofix()
    print("\nALL MCP TESTS PASSED!")
