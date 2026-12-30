# BloodCode+

A **100% upstream-compatible**, 3-layer upgrade suite for the **Blood** programming language (`anomalyco/blood`, targeting `v0.0.28`): surgical compiler patches, an AI-agent MCP harness, 6 zero-dependency / C-FFI ecosystem packages, 8 verified reference recipes, a 710+ differential conformance suite, an ownership soundness audit, and a 10-task cross-language benchmark.

- **Zero custom syntax:** every program and package stays 100% valid upstream Blood.
- **Zero format breaks:** `store_v2` and `ir` binary formats remain untouched; every compiler patch is isolated to its own `compiler/` area and rebases cleanly across Blood releases.
- **Works incrementally:** Layers 1 & 2 (MCP harness, packages, recipes, benchmark) run on stock `blood` out of the box — Layer 3 compiler patches are optional and install non-destructively into `~/.blood-code-plus`.

---

## Architecture (3 Independent Layers)

1. **Layer 1 — AI-Agent Harness & Benchmark (`mcp/`, `scripts/`, `bench/`)**
   - **`mcp/blood_agent_mcp.py`**: pure Python stdlib JSON-RPC 2.0 stdio MCP server (`blood_context`, `blood_lookup`, `blood_check_fix`, `blood_verify`). Dynamically indexes **27,402 symbols** from the active toolchain's `share/skill/{std,pkg}.sig` in ~25–30 ms, compacts project context via `blood map --sig`, and deterministically autofixes missing `needs { ... }`, missing `?`, and `blood lint --fix` with rollback safety.
   - **`scripts/upgrade_blood.sh`**: automated version-migration helper (`--check`, `--to X.Y.Z [--dry-run|--apply]`).
   - **`bench/run_bench.py`**: 10-task language-agnostic black-box CLI benchmark (`t01`–`t10`) across **Blood, Rust, Go, and Python** (40 implementations).

2. **Layer 2 — Ecosystem Packages, Recipes & Differential Hardening (`packages/`, `recipes/`)**
   - **6 Ecosystem Packages (`packages/`)** — explicit `needs`, offline test layers (`Loopback` / `FsBacked` / `Pure` / `Fake`), 0 lint warnings:
     - `packages/ai_client` — OpenAI / Anthropic / Ollama JSON models, RFC SSE parser (LF/CRLF/multiline), `LlmTransport.Loopback`
     - `packages/s3_sigv4` — AWS Signature V4 canonical signer (RFC 3986 + HMAC-SHA256) + `ObjectStore.FsBacked` over `MemFs`
     - `packages/html_dom` — arena-indexed HTML5 tokenizer, entity decoder, DOM tree, CSS selector engine
     - `packages/browser_cdp` — Chrome DevTools Protocol client + RFC 6455 binary WebSocket frame codec + `CdpTransport.Loopback`
     - `packages/vector_cffi` — C FFI cosine top-K vector search kernel (`VectorEngine.Native` / `.Pure` / `.Fake`) — **3.0 ms** on 20k × 128 (~100× faster than Python)
     - `packages/colstore_cffi` — DuckDB-style C FFI columnar filter + `GROUP BY` + top-K engine (`ColumnEngine.Native` / `.Pure` / `.Fake`) — **1.2–1.4 ms** on 500k rows × 64 groups
   - **8 Verified Reference Recipes (`recipes/01_cli_tool` .. `08_c_ffi_service`)** — 0 lint warnings, including 4.4 KB freestanding WebAssembly (`07_wasm_module`) and C FFI (`08_c_ffi_service`).
   - **710+ Differential Conformance Suite (`packages/hardening/verify_hardening.py`)** — randomized oracle testing against Python 3.14 stdlib & C `libsqlite3` covering all 6 packages, `std.{json,enc,crypto}`, and upstream `pkg/{csv,yaml,regex,bsqlite}` (**0 discrepancies**).

3. **Layer 3 — 5 Isolated Surgical Compiler Patches (`patches/0001..0005*.patch` + `install.sh`)**

| Patch | Compiler Area | What It Improves | Measured Impact |
|---|---|---|---|
| `0001-resolve-near_bound-...patch` | `compiler/resolve/` | Same-parent abbreviation, prefix, and 2-edit fuzzy `did you mean` on `unbound_name` | `std.time.secs` / `scnds` / `std.f64.power` / `std.bytes.find_by`: **4/4** `NO HINT -> exact suggestion` |
| `0002-lint-fix-ungate-...patch` | `compiler/lint/` | Ungates overlay-verified `blood lint --fix` for read-borrow `needless_clone` advice | Automatically strips redundant `.clone()` on borrowed params and re-verifies compilation |
| `0003-drive-verdicts-...patch` | `compiler/drive/test_run/` | Enables isolated test verdict caching for `--engine vm` | Repeat `blood test --engine vm`: **38–40× faster** (`3658 ms -> 96 ms`); 1-line edit: **10.4× faster** |
| `0004-emit-fp-add-opt-in-...patch` | `compiler/emit/` + `compiler/drive/env_knobs.blood` | Opt-in `BLOOD_FP_CONTRACT=fast\|reassoc` for hardware FMA (`contract`) and AVX2/NEON FP reductions (`reassoc contract`), keeping strict IEEE-754 (`off`) by default | N-Body (10M): **−16.1%** (45 FMA, within 5% of Rust); pure-Blood cosine search: **−32.6%** (12 AVX2 `%ymm` FMA) |
| `0005-own-diag-emit-explicit-...patch` | `compiler/own/` | Emits explicit `LinearCopy` guidance when duplicating a `linear` value instead of misleading `<T: std.Clone>` fallback text | Verified alongside 73-probe ownership audit (`scripts/audit_ownership.py`: **0 soundness bugs, 0 ICEs**) |

---

## Quick Start

### 1. Build & Activate the Patched Compiler (1 command)
**Prerequisites:** `git`, official `blood` (`v0.0.28`, used to bootstrap), and `clang 16+` + `lld`.

```bash
git clone https://github.com/DENX380/BloodCode-plus.git
cd BloodCode-plus
./install.sh
source ~/.blood-code-plus/activate.sh
blood --version
```

Useful installer options:
```bash
# Apply only selected patches (e.g. VM test cache + opt-in FMA/AVX2)
./install.sh --only 0003,0004

# Dry-run: verify all 5 patches apply cleanly onto a newer Blood tag
./install.sh --tag v0.0.29 --dry-run

# Build against a newer release into a custom directory
./install.sh --tag v0.0.29 --out ~/my-blood-plus
```

### 2. Install Any Included Package via `blood pkg add`

```bash
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/ai_client
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/s3_sigv4
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/html_dom
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/browser_cdp
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/vector_cffi --allow-ffi
blood pkg add github:DENX380/BloodCode-plus@v0.1.0 --path packages/colstore_cffi --allow-ffi
```

### 3. Run the AI-Agent MCP Server

```bash
# Start JSON-RPC 2.0 stdio MCP server (for Claude / Antigravity / Cursor / Codex)
python3 mcp/blood_agent_mcp.py

# Or query directly from the CLI
python3 mcp/blood_agent_mcp.py --cli blood_lookup '{"query":"std.time.secs","limit":5}'
```

### 4. Use Hardware FMA / SIMD Math Mode (Patch 0004)

```bash
# Hardware FMA instructions (preserves IEEE-754 NaN/Inf/signed-zero semantics)
BLOOD_FP_CONTRACT=fast blood build --release -o my_app

# Hardware FMA + FP reassociation for full AVX2/NEON vector reductions
BLOOD_FP_CONTRACT=reassoc blood build --release -o my_app
```

---

## 10-Task Benchmark Results (`bench/run_bench.py`)

Measured on Linux x86_64 (`t01_csv_rollup` .. `t10_sha256_merkle`, 40/40 PASS, `BloodCode+` `v0.0.28 #f7299d53`):

| Language | Pass | Total Stress (10 tasks) | Avg Binary Size | Warm Build |
|---|---:|---:|---:|---:|
| **Blood (`BloodCode+` + `BLOOD_FP_CONTRACT=fast`)** | **10/10** | **196.5 ms** | **157.0 KB** | ~33 ms |
| Blood (`BloodCode+`, strict IEEE-754 `off`) | 10/10 | 216.0 ms | **148.5 KB** | ~33 ms |
| Rust (`-C opt-level=3 -C target-cpu=x86-64-v3`) | 10/10 | 206.2 ms | 462.9 KB | 309.9 ms |
| Go (`go build`) | 10/10 | 190.4 ms | 2 803.7 KB | 43.3 ms |
| Python 3.14 | 10/10 | 5 881.5 ms | — | — |

---

## Verification Suites

```bash
python3 mcp/test_mcp.py                          # MCP tools, fuzzy lookup, autofix
python3 recipes/verify_all.py                    # 8/8 recipes + WASM + C FFI (0 lint warnings)
python3 scripts/verify_stage2.py                 # Side-by-side P1-P3 vs stock blood
python3 scripts/audit_ownership.py               # 73-probe ownership soundness & fuzz audit (P5)
python3 packages/hardening/verify_hardening.py   # 710+ differential conformance checks
python3 bench/run_bench.py                       # 10-task cross-language benchmark
```

---

## Reverting / Uninstalling

Your system `blood` installation is never modified. Open a new shell (or run `unset BLOOD_HOME`) and optionally delete `~/.blood-code-plus`.
