#!/usr/bin/env python3
"""
BloodCode+ Parallel RLVR (GRPO) Reward Engine & Best-of-N Reranker (`blood_rlvr_env.py`).

Uses Blood's fast incremental `blood check`, `blood lint`, and P3-cached `blood test --engine vm`
to score batches of `N` local-LLM candidates in parallel:
  - During RLVR / GRPO fine-tuning: computes deterministic verifiable rewards in [0.0, 1.0]
    with zero flaky I/O (thanks to `provide { MemFs, Clock.Test }`).
  - During local inference (Best-of-N): picks the winning candidate from a GPU batch
    (e.g. batch=4 costs ~1.3x time of batch=1 on memory-bound local GPUs) in milliseconds.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
sys.path.insert(0, str(ROOT / "ml_accel"))
from blood_agent_mcp import build_env, discover_toolchain
from blood_patch_fn import autofix_project

TEST_SUMMARY_RE = re.compile(r"passed=(\d+)\s+failed=(\d+).*?(?:cached=(\d+))?")


@dataclass
class CandidateScore:
    idx: int
    compile_ok: bool
    healed_by_autofix: bool
    autofix_count: int
    tests_passed: int
    tests_failed: int
    lint_warnings: int
    est_tokens: int
    reward: float
    elapsed_ms: float
    error_snippet: str = ""


def _est_tokens(code: str) -> int:
    return max(1, len(code) // 4)


def score_candidate(
    idx: int,
    candidate_code: str,
    harness_tests: str,
    package_blood: str,
    blood_bin: Path,
    env: dict[str, str],
    engine: str = "vm",
    shared_db_dir: Path | None = None,
    allow_autofix: bool = True,
) -> CandidateScore:
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=f"rlvr_c{idx}_") as td:
        pdir = Path(td)
        (pdir / "package.blood").write_text(package_blood, "utf-8")
        full_src = candidate_code.rstrip() + "\n\n" + harness_tests.lstrip()
        (pdir / "main.blood").write_text(full_src, "utf-8")

        db_args = ["--db", str(shared_db_dir)] if shared_db_dir else []
        chk = subprocess.run(
            [str(blood_bin)] + db_args + ["--format=compact", "check"],
            cwd=str(pdir),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        compile_ok = chk.returncode == 0
        healed = False
        autofix_cnt = 0
        err_snip = ""

        if not compile_ok and allow_autofix:
            af = autofix_project(pdir, max_passes=4, fix_unmarked_copy=True)
            if af["ok"]:
                compile_ok = True
                healed = True
                autofix_cnt = len(af["fixes"])
            else:
                out = (chk.stdout + "\n" + chk.stderr).strip()
                err_snip = out.splitlines()[0][:140] if out else "check failed"
        elif not compile_ok:
            out = (chk.stdout + "\n" + chk.stderr).strip()
            err_snip = out.splitlines()[0][:140] if out else "check failed"

        passed = 0
        failed = 0
        lint_warns = 0

        if compile_ok:
            test_cmd = [str(blood_bin)] + db_args + ["test"]
            if engine in ("vm", "native"):
                test_cmd += ["--engine", engine]
            elif engine == "auto":
                test_cmd += ["--engine", "vm"]
            tres = subprocess.run(
                test_cmd,
                cwd=str(pdir),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            tout = (tres.stdout + "\n" + tres.stderr).strip()
            # If VM refuses host-effect layers (e.g. MemFs), transparently fall back to native engine
            if engine in ("vm", "auto") and "refused=" in tout and "refused=0" not in tout:
                tres = subprocess.run(
                    [str(blood_bin)] + db_args + ["test"],
                    cwd=str(pdir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                tout = (tres.stdout + "\n" + tres.stderr).strip()
            m = TEST_SUMMARY_RE.search(tout)
            if m:
                passed = int(m.group(1))
                failed = int(m.group(2))
            elif tres.returncode != 0:
                failed = 1
                err_snip = tout.splitlines()[-1][:140] if tout else "test failed"

            lres = subprocess.run(
                [str(blood_bin)] + db_args + ["lint"],
                cwd=str(pdir),
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            lint_lines = [
                l for l in lres.stdout.splitlines() if l.strip() and not l.strip().startswith("ok: 0 lint")
            ]
            lint_warns = len(lint_lines)

        toks = _est_tokens(candidate_code)
        # Shaped verifiable reward in [0.0, 1.0]:
        #   0.35 compile (0.20 if needed mechanical autofix)
        #   0.50 test pass ratio
        #   0.10 zero lint warnings
        #   0.05 conciseness bonus (favors compact, non-bloated implementations)
        r_compile = 0.0 if not compile_ok else (0.20 if healed else 0.35)
        r_tests = 0.50 * (passed / max(passed + failed, 1)) if compile_ok else 0.0
        r_lint = 0.10 if (compile_ok and lint_warns == 0) else 0.0
        r_concise = 0.05 * max(0.0, 1.0 - max(0, toks - 80) / 800.0) if (compile_ok and failed == 0 and passed > 0) else 0.0
        total_r = round(r_compile + r_tests + r_lint + r_concise, 4)

        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return CandidateScore(
            idx=idx,
            compile_ok=compile_ok,
            healed_by_autofix=healed,
            autofix_count=autofix_cnt,
            tests_passed=passed,
            tests_failed=failed,
            lint_warnings=lint_warns,
            est_tokens=toks,
            reward=total_r,
            elapsed_ms=dt_ms,
            error_snippet=err_snip,
        )


def evaluate_batch(
    candidates: list[str],
    harness_tests: str,
    package_blood: str = 'Package {\n    name: "rlvr_task"\n    version: "0.1.0"\n}\n',
    engine: str = "vm",
    max_workers: int = 4,
) -> dict:
    tc = discover_toolchain()
    env = build_env(tc.blood_bin, tc.blood_cc)
    t0 = time.perf_counter()
    scores: list[CandidateScore] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(max_workers, len(candidates))) as ex:
        futs = [
            ex.submit(score_candidate, i, code, harness_tests, package_blood, tc.blood_bin, env, engine)
            for i, code in enumerate(candidates)
        ]
        for fut in futs:
            scores.append(fut.result())
    scores.sort(key=lambda s: s.idx)
    best = max(scores, key=lambda s: (s.reward, -s.est_tokens))
    wall_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "toolchain": tc.version,
        "engine": engine,
        "batch_size": len(candidates),
        "wall_ms": wall_ms,
        "throughput_evals_per_sec": round(len(candidates) / max(wall_ms / 1000.0, 0.001), 2),
        "best_idx": best.idx,
        "best_reward": best.reward,
        "scores": [asdict(s) for s in scores],
    }


def self_test() -> int:
    harness = """
test "sum_evens handles empty, odd, and mixed arrays" {
    assert(sum_evens([]) == 0)
    assert(sum_evens([1, 3, 5]) == 0)
    assert(sum_evens([2, 3, 4, 7, 10]) == 16)
}
"""
    # 4 realistic local-LLM candidates:
    #   c0: wrong logic (sums all numbers, fails tests)
    #   c1: syntax/method typo (fails compile)
    #   c2: missing `.clone()` (moved_read_param -> healed automatically by 6-class autofix!)
    #   c3: clean, idiomatic, 0-lint, concise winner!
    candidates = [
        # c0: compiles, fails test
        """namespace rlvr_task
pub fn sum_evens(xs: [u64]) -> u64 {
    let acc: u64 = 0
    for x in xs { acc += x }
    acc
}
""",
        # c1: Python/JS hallucination `.length()` -> rejected with P6 hint!
        """namespace rlvr_task
pub fn sum_evens(xs: [u64]) -> u64 {
    xs.length()
}
""",
        # c2: mechanical moved_read_param on helper -> healed by autofix, passes tests!
        """namespace rlvr_task
struct Tag { name: str }
fn make_tag(s: str) -> Tag { Tag { name: s } }
pub fn sum_evens(xs: [u64]) -> u64 {
    let _t = make_tag("ok")
    let acc: u64 = 0
    for x in xs { if x % 2 == 0 { acc += x } }
    acc
}
""",
        # c3: clean optimal winner
        """namespace rlvr_task
pub fn sum_evens(xs: [u64]) -> u64 {
    let acc: u64 = 0
    for x in xs { if (x & 1u64) == 0u64 { acc += x } }
    acc
}
""",
    ]
    report = evaluate_batch(candidates, harness, engine="vm", max_workers=4)
    print(json.dumps(report, indent=2))
    assert report["best_idx"] == 3, f"Expected candidate 3 to win, got {report['best_idx']}"
    assert report["scores"][0]["compile_ok"] and report["scores"][0]["tests_failed"] == 1
    assert not report["scores"][1]["compile_ok"]
    assert report["scores"][2]["healed_by_autofix"] and report["scores"][2]["tests_passed"] == 1
    assert report["scores"][3]["reward"] > report["scores"][2]["reward"] > report["scores"][0]["reward"] > report["scores"][1]["reward"]
    print(
        f"\n[PASS] Parallel RLVR / Best-of-4 verified! "
        f"wall={report['wall_ms']} ms ({report['throughput_evals_per_sec']} evals/sec) | "
        f"rewards={[s['reward'] for s in report['scores']]}"
    )
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    print("Usage: python3 blood_rlvr_env.py --self-test")
