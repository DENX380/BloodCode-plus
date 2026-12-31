#!/usr/bin/env bash
# BloodCode+ — Patch applicator & builder for upstream anomalyco/blood.
#
# Non-destructively applies the selected BloodCode+ patches onto an official
# Blood release tag, verifies compiler unit tests, builds a self-hosted binary
# + matching std-store, and writes <out>/activate.sh.
#
# Usage:
#   ./install.sh [options]
#
# Options:
#   --tag TAG          Upstream Blood git tag/ref (default: v0.0.28)
#   --out DIR          Installation directory (default: $HOME/.blood-code-plus)
#   --only LIST        Comma-separated patch prefixes, e.g. 0001,0003,0004 (default: all)
#   --release          Build optimized -O3 compiler (default)
#   --dev              Build fast dev compiler
#   --skip-tests       Skip targeted compiler unit tests before building
#   --dry-run          Clone & test-apply patches with git am, then exit without building
#   --source DIR       Clone from an existing local anomalyco/blood checkout (offline-friendly)
#   --keep-work        Keep temporary cloned source directory after finishing
#   -h, --help         Show this help
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH_DIR="$SCRIPT_DIR/patches"
UPSTREAM_URL="${BLOODCODE_UPSTREAM_URL:-https://github.com/anomalyco/blood.git}"

TAG="v0.0.28"
OUT_DIR="${HOME}/.blood-code-plus"
ONLY_LIST=""
BUILD_MODE="--release"
RUN_TESTS=1
DRY_RUN=0
LOCAL_SOURCE=""
KEEP_WORK=0

while [ $# -gt 0 ]; do
    case "$1" in
        --tag) TAG="${2:?missing value for --tag}"; shift 2 ;;
        --out) OUT_DIR="${2:?missing value for --out}"; shift 2 ;;
        --only) ONLY_LIST="${2:?missing value for --only}"; shift 2 ;;
        --release) BUILD_MODE="--release"; shift ;;
        --dev) BUILD_MODE="--dev"; shift ;;
        --skip-tests) RUN_TESTS=0; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        --source) LOCAL_SOURCE="${2:?missing value for --source}"; shift 2 ;;
        --keep-work) KEEP_WORK=1; shift ;;
        -h|--help)
            sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "[BloodCode+] Unknown option: $1 (try --help)" >&2
            exit 2
            ;;
    esac
done

# 1. Check prerequisites
command -v git >/dev/null 2>&1 || { echo "[BloodCode+] Error: git is required" >&2; exit 1; }

# Locate seed blood binary (PATH -> $BLOOD_HOME/bin -> $HOME/.blood/bin)
SEED_BLOOD=""
if [ -n "${BLOOD_HOME:-}" ] && [ -x "$BLOOD_HOME/bin/blood" ]; then
    SEED_BLOOD="$BLOOD_HOME/bin/blood"
elif command -v blood >/dev/null 2>&1; then
    SEED_BLOOD="$(command -v blood)"
elif [ -x "$HOME/.blood/bin/blood" ]; then
    SEED_BLOOD="$HOME/.blood/bin/blood"
fi

if [ "$DRY_RUN" -eq 0 ]; then
    if [ -z "$SEED_BLOOD" ]; then
        echo "[BloodCode+] Error: seed 'blood' compiler not found in PATH, \$BLOOD_HOME, or \$HOME/.blood." >&2
        echo "Install official Blood first: https://blood-lang.org" >&2
        exit 1
    fi
    if [ -z "${BLOOD_CC:-}" ] && ! command -v clang >/dev/null 2>&1; then
        echo "[BloodCode+] Error: 'clang' (16+) not found and BLOOD_CC is unset." >&2
        exit 1
    fi
fi

# 2. Select patches
SELECTED_PATCHES=()
for p in "$PATCH_DIR"/*.patch; do
    [ -f "$p" ] || continue
    base="$(basename "$p")"
    if [ -z "$ONLY_LIST" ]; then
        SELECTED_PATCHES+=("$p")
    else
        IFS=',' read -ra wanted <<< "$ONLY_LIST"
        for w in "${wanted[@]}"; do
            w_trim="$(echo "$w" | tr -d '[:space:]')"
            if [ -n "$w_trim" ] && [[ "$base" == "$w_trim"* ]]; then
                SELECTED_PATCHES+=("$p")
                break
            fi
        done
    fi
done

if [ "${#SELECTED_PATCHES[@]}" -eq 0 ]; then
    echo "[BloodCode+] Error: no patches matched in $PATCH_DIR (filter: '$ONLY_LIST')" >&2
    exit 1
fi

echo "[BloodCode+] Target tag : $TAG"
echo "[BloodCode+] Patches    : ${#SELECTED_PATCHES[@]} selected"
for p in "${SELECTED_PATCHES[@]}"; do
    echo "  - $(basename "$p")"
done

# 3. Prepare isolated working clone
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/bloodcode-plus-XXXXXX")"
cleanup() {
    if [ "$KEEP_WORK" -eq 0 ] && [ -d "$WORK_DIR" ]; then
        rm -rf "$WORK_DIR"
    fi
}
trap cleanup EXIT

SRC_DIR="$WORK_DIR/blood"
if [ -n "$LOCAL_SOURCE" ]; then
    echo "[BloodCode+] Cloning from local source $LOCAL_SOURCE at $TAG..."
    git clone --no-hardlinks "$LOCAL_SOURCE" "$SRC_DIR" >/dev/null 2>&1
    git -C "$SRC_DIR" checkout -q -B bloodcode-plus "$TAG"
else
    echo "[BloodCode+] Shallow-cloning $UPSTREAM_URL at tag $TAG..."
    git clone --depth 1 --branch "$TAG" "$UPSTREAM_URL" "$SRC_DIR"
    git -C "$SRC_DIR" checkout -q -B bloodcode-plus
fi

# 4. Apply patches cleanly via git am --3way
cd "$SRC_DIR"
for p in "${SELECTED_PATCHES[@]}"; do
    echo "[BloodCode+] Applying $(basename "$p")..."
    git -c user.name="BloodCode+" -c user.email="bloodcode-plus@local" am --3way "$p"
done

if [ "$DRY_RUN" -eq 1 ]; then
    echo "[BloodCode+] Dry-run succeeded: all ${#SELECTED_PATCHES[@]} patch(es) applied cleanly onto $TAG!"
    if [ "$KEEP_WORK" -eq 1 ]; then
        echo "[BloodCode+] Kept patched checkout at: $SRC_DIR"
    fi
    exit 0
fi

# 5. Run targeted compiler unit tests matching applied patches
has_patch() {
    local prefix="$1"
    for p in "${SELECTED_PATCHES[@]}"; do
        if [[ "$(basename "$p")" == "$prefix"* ]]; then
            return 0
        fi
    done
    return 1
}

if [ "$RUN_TESTS" -eq 1 ]; then
    echo "[BloodCode+] Running targeted compiler unit tests..."
    if has_patch "0001"; then "$SEED_BLOOD" test compiler/resolve/names_tests.blood; fi
    if has_patch "0002"; then "$SEED_BLOOD" test compiler/lint/fixable_tests.blood; fi
    if has_patch "0003"; then "$SEED_BLOOD" test compiler/drive/test_run/verdicts_tests.blood -k "RevokeOnly"; fi
    if has_patch "0004"; then
        "$SEED_BLOOD" test compiler/emit/cc_tests.blood -k "fp_contract"
        "$SEED_BLOOD" test compiler/drive/test_run/verdict_env_drift_tests.blood -k "verdict env tables"
    fi
    if has_patch "0005"; then "$SEED_BLOOD" test compiler/own/strict_tests.blood -k "LinearCopy"; fi
    if has_patch "0006"; then "$SEED_BLOOD" test compiler/diag/render/hints_tests.blood; fi
fi

# 6. Build patched self-hosted BloodCode+ compiler + matching std-store
mkdir -p "$OUT_DIR/bin"
OUT_BIN="$OUT_DIR/blood-custom"
echo "[BloodCode+] Building self-hosted compiler ($BUILD_MODE) -> $OUT_BIN ..."
"$SEED_BLOOD" build "$BUILD_MODE" blood.drive.main -o "$OUT_BIN"
ln -sf ../blood-custom "$OUT_DIR/bin/blood"

rm -rf "$OUT_DIR/std-store"
echo "[BloodCode+] Sealing matching std-store -> $OUT_DIR/std-store ..."
"$OUT_BIN" build --std-store "$OUT_DIR/std-store"

SEED_REAL_DIR="$(dirname "$(readlink -f "$SEED_BLOOD")")"
# Walk up one dir if seed blood lives under .../bin/blood
if [ ! -d "$SEED_REAL_DIR/share" ] && [ -d "$SEED_REAL_DIR/../share" ]; then
    SEED_REAL_DIR="$(cd "$SEED_REAL_DIR/.." && pwd)"
fi
if [ -d "$SEED_REAL_DIR/share" ]; then
    rm -rf "$OUT_DIR/share"
    ln -s "$SEED_REAL_DIR/share" "$OUT_DIR/share"
fi

cat > "$OUT_DIR/activate.sh" <<EOF
# Source this file to activate BloodCode+ in the current shell:
#   source "$OUT_DIR/activate.sh"
export BLOOD_HOME="$OUT_DIR"
case ":\${PATH:-}:" in
    *":\$BLOOD_HOME/bin:"*) ;;
    *) export PATH="\$BLOOD_HOME/bin:\$PATH" ;;
esac
EOF

echo ""
echo "[BloodCode+] Build complete!"
echo "  Version  : $("$OUT_DIR/bin/blood" --version)"
echo "  Location : $OUT_DIR"
echo ""
echo "Activate in your shell:"
echo "  source \"$OUT_DIR/activate.sh\""
echo ""
echo "Optional FMA / SIMD math boost on --release builds (Patch 0004):"
echo "  BLOOD_FP_CONTRACT=fast blood build --release -o my_app"
echo "  BLOOD_FP_CONTRACT=reassoc blood build --release -o my_app"
