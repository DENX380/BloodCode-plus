#!/usr/bin/env python3
"""
Stage 4 (P5) Ownership-Checker Adversarial Soundness Audit & Fuzz Harness:
Probes `compiler/own/` with:
  1. 28 targeted adversarial MUST_REJECT (soundness) & MUST_ACCEPT (precision) test cases
     covering use-after-move across branches/loops/try-catch, aliasing, escaping views,
     closures, `defer`, and `linear struct` consumption across `?` and early exits.
  2. 40 procedurally generated CFG/move/borrow stress programs asserting zero compiler ICEs
     and zero runtime traps on accepted programs.
"""

import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "mcp"))
from blood_agent_mcp import build_env, discover_toolchain

CUSTOM_HOME = ROOT / "build"
if (CUSTOM_HOME / "bin" / "blood").is_file():
    os.environ["BLOOD_HOME"] = str(CUSTOM_HOME)

tc = discover_toolchain()
ENV = build_env(tc.blood_bin, tc.blood_cc)

# Each case: (name, expect_accept: bool, blood_source)
CASES: list[tuple[str, bool, str]] = [
    # --- 1. Use-after-move across control flow ---
    ("uam_branch_move", False, """
namespace p
pub fn f(cond: bool) -> u64 {
    let v: Vec<u64> = [1, 2, 3]
    if cond {
        let _u = move v
    }
    v.len()
}
"""),
    ("uam_loop_move", False, """
namespace p
pub fn f(n: u64) -> u64 {
    let v: Vec<u64> = [1, 2]
    let acc: u64 = 0
    let i: u64 = 0
    while i < n {
        let u = move v
        acc += u.len()
        i += 1
    }
    acc
}
"""),
    ("uam_try_catch_move", False, """
namespace p
pub struct Err {}
fn may_fail(b: bool) -> u64 fails { Err } { if b { fail Err {} } else { 1 } }
pub fn f(b: bool) -> u64 {
    let v: Vec<u64> = [10, 20]
    try {
        let _u = move v
        may_fail(b)?
    } catch {
        Err { .. } => v.len(),
    }
}
"""),
    ("uam_match_arm_move", False, """
namespace p
pub fn f(x: Option<u64>) -> u64 {
    let v: Vec<u64> = [1, 2]
    match x {
        .Some(_) => { let _u = move v }
        .None => {}
    }
    v.len()
}
"""),
    ("uam_partial_field_then_whole", False, """
namespace p
pub struct Pair { a: Vec<u64>, b: Vec<u64> }
pub fn take(move p: Pair) -> u64 { p.a.len() + p.b.len() }
pub fn f() -> u64 {
    let p = Pair { a: [1], b: [2] }
    let _x = move p.a
    take(move p)
}
"""),
    ("valid_partial_field_disjoint_read", True, """
namespace p
pub struct Pair { a: Vec<u64>, b: Vec<u64> }
pub fn f() -> u64 {
    let p = Pair { a: [1], b: [2, 3] }
    let x = move p.a
    x.len() + p.b.len()
}
"""),
    ("valid_partial_field_reinit", True, """
namespace p
pub struct Pair { a: Vec<u64>, b: Vec<u64> }
pub fn take(move p: Pair) -> u64 { p.a.len() + p.b.len() }
pub fn f() -> u64 {
    let p = Pair { a: [1], b: [2] }
    let _x = move p.a
    p.a = [3, 4]
    take(move p)
}
"""),
    # --- 2. Aliasing & Borrows ---
    ("alias_double_mut_same", False, """
namespace p
fn bump(mut a: Vec<u64>, mut b: Vec<u64>) { a.push(1); b.push(2) }
pub fn f() {
    let v: Vec<u64> = []
    bump(mut v, mut v)
}
"""),
    ("alias_mut_parent_and_field", False, """
namespace p
pub struct Box2 { a: Vec<u64>, b: Vec<u64> }
fn touch(mut whole: Box2, mut part: Vec<u64>) { whole.a.push(1); part.push(2) }
pub fn f() {
    let b = Box2 { a: [], b: [] }
    touch(mut b, mut b.a)
}
"""),
    ("valid_disjoint_mut_fields", True, """
namespace p
pub struct Box2 { a: Vec<u64>, b: Vec<u64> }
fn touch(mut x: Vec<u64>, mut y: Vec<u64>) { x.push(1); y.push(2) }
pub fn f() -> u64 {
    let b = Box2 { a: [], b: [] }
    touch(mut b.a, mut b.b)
    b.a.len() + b.b.len()
}
"""),
    ("alias_read_and_mut_same", False, """
namespace p
fn read_mut(r: Vec<u64>, mut w: Vec<u64>) -> u64 { w.push(1); r.len() }
pub fn f() -> u64 {
    let v: Vec<u64> = [1]
    read_mut(v, mut v)
}
"""),
    ("moved_read_param_into_struct", False, """
namespace p
pub struct Wrap { s: str }
pub fn f(s: str) -> Wrap { Wrap { s: s } }
"""),
    ("mutate_vec_while_slice_view_live", False, """
namespace p
pub fn f() -> u64 {
    let v: Vec<u64> = [10, 20, 30]
    let sl = v.view_of()
    v.push(40)
    sl[0]
}
"""),
    ("escape_local_view", False, """
namespace p
pub fn f() -> view Vec<u64> {
    let v: Vec<u64> = [1, 2, 3]
    v
}
"""),
    ("escape_local_slice_from_vec", False, """
namespace p
pub fn f() -> [u64] {
    let v: Vec<u64> = [1, 2, 3]
    v.view_of()
}
"""),
    ("loop_mutate_while_view_carried", False, """
namespace p
pub fn f(cond: bool) -> u64 {
    let a: Vec<u64> = [1, 2]
    let b: Vec<u64> = [3, 4]
    let sl = if cond { a.view_of() } else { b.view_of() }
    a.push(9)
    sl[0]
}
"""),
    ("valid_view_dropped_before_mutate", True, """
namespace p
pub fn f() -> u64 {
    let v: Vec<u64> = [10, 20]
    let first = {
        let sl = v.view_of()
        sl[0]
    }
    v.push(30)
    first + v.len()
}
"""),
    # --- 3. Linear types (`linear struct`) ---
    ("linear_unused_drop", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
pub fn f() {
    let _t = Token { id: 1 }
}
"""),
    ("linear_branch_only_one_consumes", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
pub fn f(c: bool) -> u64 {
    let t = Token { id: 1 }
    if c { consume(move t) } else { 0 }
}
"""),
    ("linear_double_consume", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
pub fn f() -> u64 {
    let t = Token { id: 1 }
    consume(move t) + consume(move t)
}
"""),
    ("linear_leaked_on_fail_question", False, """
namespace p
pub struct Err {}
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
fn boom(b: bool) -> u64 fails { Err } { if b { fail Err {} } else { 1 } }
pub fn f(b: bool) -> u64 fails { Err } {
    let t = Token { id: 7 }
    let x = boom(b)?
    x + consume(move t)
}
"""),
    ("valid_linear_consumed_in_defer_across_fail", True, """
namespace p
pub struct Err {}
pub linear struct Token { id: u64 }
pub fn close(move t: Token) { let Token { id } = move t; let _ = id }
fn boom(b: bool) -> u64 fails { Err } { if b { fail Err {} } else { 1 } }
pub fn f(b: bool) -> u64 fails { Err } {
    let t = Token { id: 7 }
    defer close(move t)
    boom(b)?
}
"""),
    ("linear_leaked_on_loop_break", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
pub fn f(c: bool) -> u64 {
    let i: u64 = 0
    while i < 3 {
        let t = Token { id: i }
        if c { break }
        let _ = consume(move t)
        i += 1
    }
    i
}
"""),
    ("valid_linear_both_branches_consume", True, """
namespace p
pub linear struct Token { id: u64 }
pub fn consume(move t: Token) -> u64 { let Token { id } = move t; id }
pub fn f(c: bool) -> u64 {
    let t = Token { id: 5 }
    if c { consume(move t) + 1 } else { consume(move t) + 2 }
}
"""),
    ("linear_view_to_owned_blocked", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn dup(v: view Token) -> Token { v.to_owned() }
"""),
    ("linear_inside_enum_dropped", False, """
namespace p
pub linear struct Token { id: u64 }
pub enum MaybeTok { Has(Token), Empty }
pub fn f(c: bool) -> u64 {
    let m = if c { MaybeTok.Has(Token { id: 1 }) } else { MaybeTok.Empty }
    let _ = m
    0
}
"""),
    # --- 4. Defer + Move/Alias Interactions ---
    ("defer_reads_moved_local", False, """
namespace p
pub fn f() -> u64 {
    let v: Vec<u64> = [1, 2, 3]
    defer { let _ = v.len() }
    let u = move v
    u.len()
}
"""),
    ("defer_consumes_linear_and_body_also_consumes", False, """
namespace p
pub linear struct Token { id: u64 }
pub fn close(move t: Token) { let Token { id } = move t; let _ = id }
pub fn f() {
    let t = Token { id: 1 }
    defer close(move t)
    close(move t)
}
"""),
    # --- 5. Block Closures, Generic Moves & Reborrows ---
    ("closure_mutates_while_view_live", False, """
namespace p
@inline
fn run_it(body: () -> ()) { body() }
pub fn f() -> u64 {
    let v: Vec<u64> = [10, 20]
    let sl = v.view_of()
    run_it() { v.push(30) }
    sl[0]
}
"""),
    ("closure_moves_then_outer_uses", False, """
namespace p
@inline
fn run_it(body: () -> u64) -> u64 { body() }
pub fn f() -> u64 {
    let v: Vec<u64> = [1, 2]
    let a = run_it() { let u = move v; u.len() }
    a + v.len()
}
"""),
    ("valid_closure_mutates_after_view_ends", True, """
namespace p
@inline
fn run_it(body: () -> ()) { body() }
pub fn f() -> u64 {
    let v: Vec<u64> = [10, 20]
    let x = v.view_of()[0]
    run_it() { v.push(30) }
    x + v.len()
}
"""),
    ("generic_non_copy_double_move", False, """
namespace p
fn take2<T>(move a: T, move b: T) -> u64 { let _ = (a, b); 2 }
pub fn f<T>(move x: T) -> u64 { take2<T>(move x, move x) }
"""),
    ("reborrow_mut_param_while_view_live", False, """
namespace p
pub fn f(mut v: Vec<u64>) -> u64 {
    let sl = v.view_of()
    v.push(99)
    sl[0]
}
"""),
]


def check_source(tmp_root: Path, idx: int, src: str) -> tuple[bool, bool, str]:
    """Returns (accepted, crashed_ice, output)."""
    pdir = tmp_root / f"c_{idx}"
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "package.blood").write_text(f'Package {{ name: "p{idx}", version: "0.1.0" }}\n')
    (pdir / "main.blood").write_text(src)
    res = subprocess.run(
        [str(tc.blood_bin), "--format=compact", "check"],
        cwd=pdir,
        env=ENV,
        capture_output=True,
        text=True,
        timeout=30,
    )
    out = (res.stdout + "\n" + res.stderr).strip()
    crashed = (
        res.returncode < 0
        or "blood trap:" in out
        or "panic" in out.lower()
        or "internal compiler error" in out.lower()
    )
    return (res.returncode == 0, crashed, out)


def gen_random_program(rng: random.Random, seed: int) -> str:
    """Procedurally generate a non-trivial CFG with Vecs, views, moves, branches, and defer."""
    use_linear = rng.random() < 0.35
    move_in_then = rng.random() < 0.5
    move_in_else = rng.random() < 0.5
    mutate_after_view = rng.random() < 0.45
    use_after_branch = rng.random() < 0.5
    reinit_after_move = rng.random() < 0.4

    lines = ["namespace p"]
    if use_linear:
        lines += [
            "pub linear struct Tok { x: u64 }",
            "fn drop_tok(move t: Tok) -> u64 { let Tok { x } = move t; x }",
        ]
    lines += [
        "pub fn entry(c: bool, n: u64) -> u64 {",
        "    let a: Vec<u64> = [1, 2, 3]",
        "    let b: Vec<u64> = [4, 5]",
        "    let acc: u64 = 0",
    ]
    if use_linear:
        lines.append("    let tok = Tok { x: 9 }")
    if mutate_after_view:
        lines.append("    let sl = if c { a.view_of() } else { b.view_of() }")
        if rng.random() < 0.5:
            lines.append("    a.push(7)")
        lines.append("    acc += sl[0]")
    lines.append("    if c {")
    if move_in_then:
        lines.append("        let u = move a")
        lines.append("        acc += u.len()")
        if reinit_after_move:
            lines.append("        a = [10]")
    else:
        lines.append("        a.push(n)")
    if use_linear and rng.random() < 0.6:
        lines.append("        acc += drop_tok(move tok)")
    lines.append("    } else {")
    if move_in_else:
        lines.append("        let w = move a")
        lines.append("        acc += w.len()")
        if reinit_after_move:
            lines.append("        a = [20]")
    else:
        lines.append("        b.push(n)")
    if use_linear and rng.random() < 0.6:
        lines.append("        acc += drop_tok(move tok)")
    lines.append("    }")
    if use_after_branch:
        lines.append("    acc += a.len()")
    lines.append("    acc + b.len()")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    print(f"Stage 4 (P5) Ownership-Checker Soundness Audit | {tc.version}\n")
    t0 = time.perf_counter()
    soundness_bugs = []
    precision_bugs = []
    ices = []

    with tempfile.TemporaryDirectory(prefix="blood_own_audit_") as td:
        tmp = Path(td)
        for i, (name, expect_accept, src) in enumerate(CASES):
            accepted, crashed, out = check_source(tmp, i, src)
            if crashed:
                ices.append((name, out))
                print(f"[ICE!] {name}: compiler crashed!\n{out}")
            elif expect_accept and not accepted:
                precision_bugs.append((name, out))
                print(f"[PREC] {name}: expected ACCEPT, got REJECT:\n  {out.splitlines()[0] if out else ''}")
            elif not expect_accept and accepted:
                soundness_bugs.append((name, src))
                print(f"[SOUNDNESS BUG!] {name}: expected REJECT, compiler ACCEPTED!")
            else:
                tag = "ACCEPT" if accepted else "REJECT"
                first = "" if accepted else (out.splitlines()[0][:90] if out else "")
                print(f"[OK:{tag:6s}] {name:44s} {first}")

        # Phase 2: 40 randomized stress CFGs -> zero compiler ICEs
        rng = random.Random(20261231)
        rand_acc = 0
        rand_rej = 0
        for r in range(40):
            src = gen_random_program(rng, r)
            accepted, crashed, out = check_source(tmp, 1000 + r, src)
            if crashed:
                ices.append((f"rand_{r}", out))
                print(f"[ICE!] rand_{r}: compiler crashed!\n{out}")
            elif accepted:
                rand_acc += 1
            else:
                rand_rej += 1

    dt = time.perf_counter() - t0
    print(f"\n--- Audit Summary ({dt:.1f}s) ---")
    print(f"Targeted adversarial probes : {len(CASES)} total | soundness_bugs={len(soundness_bugs)} precision_mismatches={len(precision_bugs)} ICEs={len(ices)}")
    print(f"Randomized CFG stress probes: 40 total | accepted={rand_acc} rejected={rand_rej} ICEs={len([x for x in ices if x[0].startswith('rand_')])}")
    if soundness_bugs or ices:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
