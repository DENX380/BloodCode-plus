# BloodCode+

A lightweight, modular, and **100% upstream-compatible** surgical patch stack for the **Blood** programming language compiler (`anomalyco/blood`, targeting `v0.0.28`).

- **Zero custom syntax:** every program written for `BloodCode+` remains 100% valid upstream Blood.
- **Zero format breaks:** `store_v2` and `ir` binary formats stay untouched; each patch is isolated to its own `compiler/` area for clean rebasing across releases.
- **Non-destructive install:** installs side-by-side in `~/.blood-code-plus` and activates via `BLOOD_HOME`, leaving your system `blood` untouched.

---

## Included Patches (`patches/`, 5 independent patches, ~48 KB total)

| Patch | Compiler Area | What It Improves | Measured Impact |
|---|---|---|---|
| `0001-resolve-near_bound-...patch` | `compiler/resolve/` | Adds same-parent abbreviation, prefix, and 2-edit fuzzy `did you mean` suggestions on `unbound_name` | `std.time.secs` / `scnds` / `std.f64.power` / `std.bytes.find_by`: **4/4** `NO HINT -> exact suggestion` |
| `0002-lint-fix-ungate-...patch` | `compiler/lint/` | Ungates overlay-verified `blood lint --fix` autofix for read-borrow `needless_clone` advice | Automatically strips redundant `.clone()` on borrowed arguments and re-verifies compilation |
| `0003-drive-verdicts-...patch` | `compiler/drive/test_run/` | Enables isolated test verdict caching for `--engine vm` (keyed separately from `.Auto`/native) | Repeat `blood test --engine vm`: **38–40× faster** (`3658 ms -> 96 ms`); 1-line leaf edit: **10.4× faster** |
| `0004-emit-fp-add-opt-in-...patch` | `compiler/emit/` + `compiler/drive/env_knobs.blood` | Adds opt-in `BLOOD_FP_CONTRACT=fast\|reassoc` for hardware FMA (`contract`) and AVX2/NEON FP reductions (`reassoc contract`), with strict IEEE-754 (`off`) preserved by default | N-Body (10M): **−16.1%** (45 FMA insns, within 5% of Rust); pure-Blood cosine search: **−32.6%** (12 AVX2 `%ymm` FMA) |
| `0005-own-diag-emit-explicit-...patch` | `compiler/own/` | Emits explicit `LinearCopy` guidance when attempting to duplicate a `linear` value (`.to_owned()`/`.clone()`) instead of misleading `<T: std.Clone>` fallback text | Eliminates confusing diagnostic loops on linear types for both humans and AI agents |

---

## Quick Install (1 command)

**Prerequisites:** `git`, official `blood` (`v0.0.28`, used as the bootstrap compiler), and `clang 16+` + `lld`.

```bash
git clone https://github.com/DENX380/BloodCode-plus.git
cd BloodCode-plus
./install.sh
source ~/.blood-code-plus/activate.sh
blood --version
```

### Useful `./install.sh` Options

```bash
# Apply only selected patches (e.g. VM test cache + opt-in FMA/AVX2)
./install.sh --only 0003,0004

# Dry-run: verify all patches apply cleanly onto a newer Blood tag without building
./install.sh --tag v0.0.29 --dry-run

# Build against a newer release into a custom directory
./install.sh --tag v0.0.29 --out ~/my-blood-plus

# Offline build from an existing local anomalyco/blood clone
./install.sh --source /path/to/blood --tag v0.0.28
```

---

## Manual Application (without `install.sh`, 4 commands)

If you prefer applying the raw `.patch` files directly:

```bash
# 1. Shallow-clone upstream Blood at the target release tag
git clone --depth 1 --branch v0.0.28 https://github.com/anomalyco/blood.git
cd blood

# 2. Apply all 5 patches (or any individual patch)
git am --3way /path/to/BloodCode-plus/patches/*.patch

# 3. Build the self-hosted compiler and seal its matching std-store
mkdir -p ../blood-code-plus/bin
blood build --release blood.drive.main -o ../blood-code-plus/blood-custom
ln -sf ../blood-custom ../blood-code-plus/bin/blood
../blood-code-plus/blood-custom build --std-store ../blood-code-plus/std-store
ln -s "$(dirname "$(readlink -f "$(command -v blood)")")/share" ../blood-code-plus/share

# 4. Activate in the current shell
export BLOOD_HOME="$PWD/../blood-code-plus"
export PATH="$BLOOD_HOME/bin:$PATH"
blood --version
```

---

## Using Hardware FMA / SIMD Math Mode (Patch 0004)

By default, `BloodCode+` preserves upstream Blood's strict deterministic IEEE-754 floating-point semantics (`BLOOD_FP_CONTRACT=off`).  
For numerical, scientific, game physics, or ML `--release` builds, opt in via environment variable:

```bash
# Hardware FMA instructions (preserves IEEE-754 NaN/Inf/signed-zero semantics)
BLOOD_FP_CONTRACT=fast blood build --release -o my_app

# Hardware FMA + FP reassociation for full AVX2/NEON vector reductions
BLOOD_FP_CONTRACT=reassoc blood build --release -o my_app
```

Object caches are automatically key-isolated across `off`, `fast`, and `reassoc`.

---

## Reverting / Uninstalling

Your system `blood` installation is never modified. To switch back to stock Blood, simply open a new terminal (or run `unset BLOOD_HOME`) and optionally delete `~/.blood-code-plus`.
