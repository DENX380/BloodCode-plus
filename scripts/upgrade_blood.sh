#!/usr/bin/env bash
# Version-resilient Blood upgrade & migration pipeline for all Blood projects in this repo.
# Usage:
#   ./scripts/upgrade_blood.sh --check
#   ./scripts/upgrade_blood.sh --to 0.0.29 [--dry-run] [--apply]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=env.sh
source "$SCRIPT_DIR/env.sh"

MODE="check"
TARGET_VER=""
APPLY=0

while [ $# -gt 0 ]; do
    case "$1" in
        --check) MODE="check"; shift ;;
        --to) MODE="upgrade"; TARGET_VER="${2:?missing version}"; shift 2 ;;
        --dry-run) APPLY=0; shift ;;
        --apply) APPLY=1; shift ;;
        -h|--help)
            echo "Usage: $0 --check | --to X.Y.Z [--dry-run | --apply]"
            exit 0
            ;;
        *) echo "Unknown arg: $1" >&2; exit 2 ;;
    esac
done

echo "[upgrade] Active blood: $(blood --version)"
echo "[upgrade] Active BLOOD_CC: ${BLOOD_CC:-<unset>}"

if [ "$MODE" = "check" ]; then
    set +e
    blood update --check
    rc=$?
    set -e
    if [ "$rc" -eq 0 ]; then
        echo "[upgrade] Up to date."
    elif [ "$rc" -eq 1 ]; then
        echo "[upgrade] Newer Blood toolchain available! Run: $0 --to <X.Y.Z> --dry-run"
    else
        echo "[upgrade] Update check returned rc=$rc (offline or paused)."
    fi
    exit 0
fi

echo "[upgrade] Target version: $TARGET_VER (apply=$APPLY)"
if [ "$APPLY" -eq 1 ]; then
    blood toolchain install "$TARGET_VER" || true
    blood toolchain default "$TARGET_VER"
fi

# Locate all Blood packages in recipes/ and packages/
mapfile -t PKGS < <(find "$ROOT_DIR/recipes" "$ROOT_DIR/packages" -maxdepth 3 -name "package.blood" 2>/dev/null | sort)
echo "[upgrade] Found ${#PKGS[@]} Blood packages to migrate/verify."

FAILURES=0
for manifest in "${PKGS[@]}"; do
    pdir="$(dirname "$manifest")"
    rel="${pdir#$ROOT_DIR/}"
    echo ""
    echo "=== [$rel] ==="
    (
        cd "$pdir"
        if [ -f "package.lock" ]; then
            if [ "$APPLY" -eq 1 ]; then
                blood pkg update || true
            else
                blood pkg update --dry-run || true
            fi
        fi
        if [ "$APPLY" -eq 1 ]; then
            blood rewrite --to "$TARGET_VER" --apply --allow-dirty || true
            blood lint --fix || true
        else
            blood rewrite --to "$TARGET_VER" || true
            blood lint --fix --dry-run || true
        fi
        if ! blood --format=compact check; then
            echo "[FAIL] check failed in $rel"
            exit 1
        fi
        if ! blood test; then
            echo "[FAIL] test failed in $rel"
            exit 1
        fi
    ) || FAILURES=$((FAILURES + 1))
done

echo ""
if [ "$FAILURES" -gt 0 ]; then
    echo "[upgrade] $FAILURES package(s) need manual/agent patching."
    API_DIFF="${BLOOD_HOME:-$HOME/.blood}/default/share/migrations/api-diff.txt"
    if [ -f "$API_DIFF" ]; then
        echo "[upgrade] Relevant API diff available at: $API_DIFF"
        head -n 40 "$API_DIFF"
    fi
    exit 1
fi

echo "[upgrade] All ${#PKGS[@]} packages migrated and verified cleanly!"
