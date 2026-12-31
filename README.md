# BloodCode+

A **100% upstream-compatible**, 4-layer upgrade and **local-LLM acceleration suite** for the **Blood** programming language (`anomalyco/blood`, targeting `v0.0.28`): 6 surgical compiler patches, an AI-agent MCP server (`v0.2.0`), 7 zero-dependency / C-FFI ecosystem packages (including `stdx`), 8 verified recipes, a 710+ differential conformance suite, an ownership soundness audit, a 10-task cross-language benchmark, and a complete **SFT / GRPO / GBNF local-model fine-tuning & inference acceleration kit**.

- **Zero custom syntax:** every program, dataset, and package stays 100% valid upstream Blood.
- **Zero format breaks:** `store_v2` and `ir` binary formats remain untouched; every compiler patch is isolated to its own `compiler/` area and rebases cleanly across Blood releases via `git am --3way`.
- **Works incrementally:** Layers 1, 2, and 4 (MCP harness, `stdx`, ecosystem packages, GBNF grammars, surgical patcher, RLVR verifier, SFT datasets) work on stock `blood` out of the box — Layer 3 compiler patches install non-destructively into `~/.blood-code-plus`.

---

## Architecture (4 Independent Layers)

### 1. Layer 1 — AI-Agent MCP Harness & Benchmark (`mcp/`, `scripts/`, `bench/`)
- **`mcp/blood_agent_mcp.py` (`v0.2.0`)**: pure Python stdlib JSON-RPC 2.0 stdio MCP server exposing **5 tools**:
  - `blood_context` — active `SKILL.md` quick card + `blood map --sig` typed project map (**−87.1%** prompt bytes vs raw source) + `api-diff.txt`
  - `blood_lookup` — exact, glob, and fuzzy search across **27,402** `std.sig` + `pkg.sig` + workspace symbols (~25–35 ms)
  - `blood_check_fix` — incremental `blood check` + automatic `did_you_mean` + **6-class deterministic autofix** (`needs`, `?`, `.clone()` on `moved_read_param`, unambiguous single P1 `unbound_name`, `@derive(Copy)` on `unmarked_copy`, `blood lint --fix` including P2 `needless_clone`)
  - `blood_patch_fn` — surgical single-function splice (`file` + `fn_name` + `code`) or `<<<SEARCH/===/>>>REPLACE` patcher + 6-class autofix + atomic rollback on unrecoverable errors
  - `blood_verify` — native/VM tests, fuzzing, lint, and `--alloc` PMU profiling
- **`scripts/upgrade_blood.sh`**: automated version-migration helper (`--check`, `--to X.Y.Z [--dry-run|--apply]`).
- **`bench/run_bench.py`**: 10-task language-agnostic black-box CLI benchmark (`t01`–`t10`) across **Blood, Rust, Go, and Python** (40 implementations).

### 2. Layer 2 — Ecosystem Packages, Recipes & Differential Hardening (`packages/`, `recipes/`)
- **7 Ecosystem Packages (`packages/`)** — explicit `needs`, offline test layers (`Loopback` / `FsBacked` / `MemFs` / `Pure` / `Fake`), 0 lint warnings:
  - `packages/stdx` — **22 concise, token-efficient stdlib helpers** (`read_stdin`, `println`/`eprintln`, `read_file_str`/`write_file_str`, `arg_or`, `parse_{u64,i64}_or`, `lines`/`non_empty_lines`/`join`, `sum_*`/`min_u64`/`max_u64`, `sort_*`, `unique_sorted_str`) cutting boilerplate by **−48.9% tokens** on file-processing tasks
  - `packages/ai_client` — OpenAI / Anthropic / Ollama JSON models, RFC SSE parser (LF/CRLF/multiline), `LlmTransport.Loopback`
  - `packages/s3_sigv4` — AWS Signature V4 canonical signer (RFC 3986 + HMAC-SHA256) + `ObjectStore.FsBacked` over `MemFs`
  - `packages/html_dom` — arena-indexed HTML5 tokenizer, entity decoder, DOM tree, CSS selector engine
  - `packages/browser_cdp` — Chrome DevTools Protocol client + RFC 6455 binary WebSocket frame codec + `CdpTransport.Loopback`
  - `packages/vector_cffi` — C FFI cosine top-K vector search kernel (`VectorEngine.Native` / `.Pure` / `.Fake`) — **3.0 ms** on 20k × 128 (~100× faster than Python)
  - `packages/colstore_cffi` — DuckDB-style C FFI columnar filter + `GROUP BY` + top-K engine (`ColumnEngine.Native` / `.Pure` / `.Fake`) — **1.2–1.4 ms** on 500k rows × 64 groups
- **8 Verified Reference Recipes (`recipes/01_cli_tool` .. `08_c_ffi_service`)** — 0 lint warnings, including 4.4 KB freestanding WebAssembly (`07_wasm_module`) and C FFI (`08_c_ffi_service`).
- **710+ Differential Conformance Suite (`packages/hardening/verify_hardening.py`)** — randomized oracle testing against Python 3.14 stdlib & C `libsqlite3` covering ecosystem packages, `std.{json,enc,crypto}`, and upstream `pkg/{csv,yaml,regex,bsqlite}` (**0 discrepancies**).

### 3. Layer 3 — 6 Isolated Surgical Compiler Patches (`patches/0001..0006*.patch` + `install.sh`)

| Patch | Compiler Area | What It Improves | Measured Impact |
|---|---|---|---|
| `0001-resolve-near_bound-...patch` | `compiler/resolve/` | Same-parent abbreviation, prefix, and 2-edit fuzzy `did you mean` on `unbound_name` | `std.time.secs` / `scnds` / `std.f64.power` / `std.bytes.find_by`: **4/4** `NO HINT -> exact suggestion` |
| `0002-lint-fix-ungate-...patch` | `compiler/lint/` | Ungates overlay-verified `blood lint --fix` for read-borrow `needless_clone` advice | Automatically strips redundant `.clone()` on borrowed params and re-verifies compilation |
| `0003-drive-verdicts-...patch` | `compiler/drive/test_run/` | Enables isolated test verdict caching for `--engine vm` | Repeat `blood test --engine vm`: **30.2× faster** (`2738 ms -> 91 ms`); 1-line edit: **6.4× faster** (`2881 ms -> 452 ms`) |
| `0004-emit-fp-add-opt-in-...patch` | `compiler/emit/` + `compiler/drive/env_knobs.blood` | Opt-in `BLOOD_FP_CONTRACT=fast\|reassoc` for hardware FMA (`contract`) and AVX2/NEON FP reductions (`reassoc contract`), keeping strict IEEE-754 (`off`) by default | N-Body (10M): **−16.1%** (45 FMA, within 5% of Rust); pure-Blood cosine search: **−32.6%** (12 AVX2 `%ymm` FMA) |
| `0005-own-diag-emit-explicit-...patch` | `compiler/own/` | Emits explicit `LinearCopy` guidance when duplicating a `linear` value instead of misleading `<T: std.Clone>` fallback text | Verified alongside 73-probe ownership audit (`scripts/audit_ownership.py`: **0 soundness bugs, 0 ICEs**) |
| `0006-diag-hints-add-18-...patch` | `compiler/diag/render/` | Adds **18 cross-language dot-call hints** (Python/JS/C++/Go `.length`, `.size`, `.strip`, `.trim_space`, `.split_lines`, `.startsWith`/`.endsWith`, `.has_key`, `.indexOf`, `.push_back`, `.lowercase`/`.uppercase` -> exact Blood idioms) | **7/7** side-by-side LLM method hallucinations: `NO HINT -> exact Blood idiom` on first compile |

### 4. Layer 4 — Local-Model Fine-Tuning & Inference Acceleration Kit (`ml_accel/`)
Purpose-built to maximize generation speed and first-shot accuracy for fine-tuned local LLMs (7B–32B) on Blood:
- **Constrained Decoding Grammars (`llama.cpp` GBNF):**
  - `ml_accel/blood_patch.gbnf` — enforces strict `<<<SEARCH <file>\n...\n===\n...\n>>>REPLACE` output with zero markdown/chatter wrappers (validated by `ml_accel/validate_gbnf.py`)
  - `ml_accel/blood_fn.gbnf` — constrains top-level `fn`/`struct`/`test` generation to valid Blood grammar, blocking Rust/Python syntax hallucinations (`&self`, `let mut`, `def`) at sampling time
- **Surgical Patch & 6-Class Deterministic Auto-Fix CLI (`ml_accel/blood_patch_fn.py`):**
  - Replaces individual functions or applies GBNF `SEARCH/REPLACE` blocks, then deterministically heals mechanical compiler/lint errors (`needs`, `?`, `.clone()`, single P1 typos, `@derive(Copy)`, `lint --fix`) without burning another LLM round-trip — with automatic rollback if unrecoverable.
- **Parallel RLVR / GRPO Reward Engine & Best-of-N Reranker (`ml_accel/blood_rlvr_env.py`):**
  - Evaluates batches of `N` candidates in parallel via `blood check` + 6-class autofix + `blood lint` + P3-cached `blood test --engine vm` (with transparent fallback to native execution for `MemFs`/host-service tests).
  - Measured throughput on Best-of-4 self-test: **4 candidates verified in 739.9 ms (`5.41 evals/sec`)**, cleanly ranking optimal winner (`1.0`) > autofix-healed (`0.85`) > wrong-logic (`0.45`) > compile-error (`0.0`).
- **Compiler-Verified SFT & RLVR Datasets (`ml_accel/build_sft_dataset.py` -> `ml_accel/datasets/`):**
  - **102 compiler-verified examples** across 4 JSONL files (`sft_code_gen.jsonl`: 25, `sft_fn_diffs.jsonl`: 55, `sft_error_repair.jsonl`: 14 live P1/P2/P5/P6/ownership/effects trajectories, `rlvr_tasks.jsonl`: 8 GRPO tasks).

#### Measured Local-Model Acceleration Telemetry (`build_sft_dataset.py`)

| Accelerator | Metric | Measured Result |
|---|---|---|
| `blood map --sig` context compression | Signature map vs raw source (25 packages) | **12.9%** of raw bytes (**−87.1% prompt tokens**) |
| `blood_patch_fn` surgical diff output | Patch tokens vs full-file rewrite (55 edits) | **11.0%** of full file (**−89.0% output tokens / ~9.1× fewer**) |
| `packages/stdx` concise helpers | Identical file-stats CLI task (`raw std` vs `stdx`) | `24 -> 11` lines, `223 -> 114` tokens (**−48.9% tokens**) |
| Patch `0003` VM verdict cache | 48-test 12-module suite (`--engine vm`) | **30.2× faster** no-op (`91 ms`), **6.4× faster** 1-line edit (`452 ms`) |
| `blood_rlvr_env.py` parallel verifier | Best-of-4 candidate batch (compile + autofix + test + lint) | **739.9 ms** total (**5.41 evals/sec**) |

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
# Apply only selected patches (e.g. VM test cache + opt-in FMA/AVX2 + LLM hints)
./install.sh --only 0003,0004,0006

# Dry-run: verify all 6 patches apply cleanly onto a newer Blood tag
./install.sh --tag v0.0.29 --dry-run

# Build against a newer release into a custom directory
./install.sh --tag v0.0.29 --out ~/my-blood-plus
```

### 2. Install Any Included Package via `blood pkg add`

```bash
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/stdx
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/ai_client
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/s3_sigv4
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/html_dom
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/browser_cdp
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/vector_cffi --allow-ffi
blood pkg add github:DENX380/BloodCode-plus@v0.2.0 --path packages/colstore_cffi --allow-ffi
```

### 3. Run the AI-Agent MCP Server & Local-LLM Acceleration Tools

```bash
# Start JSON-RPC 2.0 stdio MCP server (5 tools, v0.2.0)
python3 mcp/blood_agent_mcp.py

# Constrained decoding with llama.cpp (zero syntax/wrapper errors)
llama-cli -m your-blood-lora.gguf --grammar-file ml_accel/blood_patch.gbnf -p "..."

# Apply a model-generated SEARCH/REPLACE patch with 6-class deterministic autofix & rollback
python3 ml_accel/blood_patch_fn.py --dir ./my_pkg --code-file patch.txt

# Score Best-of-N / GRPO RLVR candidates in parallel
python3 ml_accel/blood_rlvr_env.py --self-test

# Regenerate & compiler-verify all 102 SFT/RLVR training examples
python3 ml_accel/build_sft_dataset.py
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

Measured on Linux x86_64 (`t01_csv_rollup` .. `t10_sha256_merkle`, 40/40 PASS):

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
python3 mcp/test_mcp.py                          # 5 MCP tools, fuzzy lookup, 6-class autofix, surgical patch + rollback
python3 ml_accel/validate_gbnf.py                # Validate llama.cpp GBNF grammars (0 undefined/dead rules)
python3 ml_accel/blood_rlvr_env.py --self-test   # Parallel RLVR / Best-of-4 reward verification
python3 ml_accel/build_sft_dataset.py            # Regenerate & compiler-verify 102 SFT/RLVR examples + stdx benchmark
python3 recipes/verify_all.py                    # 8/8 recipes + WASM + C FFI (0 lint warnings)
python3 scripts/verify_stage2.py                 # Side-by-side P1, P2, P3, P6 vs stock blood
python3 scripts/audit_ownership.py               # 73-probe ownership soundness & fuzz audit (P5)
python3 packages/hardening/verify_hardening.py   # 710+ differential conformance checks
python3 bench/run_bench.py                       # 10-task cross-language benchmark
```

---

## Reverting / Uninstalling

Your system `blood` installation is never modified. Open a new shell (or run `unset BLOOD_HOME`) and optionally delete `~/.blood-code-plus`.
