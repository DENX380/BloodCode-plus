#!/usr/bin/env bash
# Environment auto-detection for BloodCode+.
# Prefers explicit BLOOD_HOME, then ~/.blood-code-plus, then stock ~/.blood.

if [ -z "${BLOOD_HOME:-}" ]; then
    if [ -x "$HOME/.blood-code-plus/bin/blood" ]; then
        export BLOOD_HOME="$HOME/.blood-code-plus"
    elif [ -x "$HOME/.blood/bin/blood" ]; then
        export BLOOD_HOME="$HOME/.blood"
    fi
fi

if [ -n "${BLOOD_HOME:-}" ] && [ -d "$BLOOD_HOME/bin" ]; then
    case ":${PATH:-}:" in
        *":$BLOOD_HOME/bin:"*) ;;
        *) export PATH="$BLOOD_HOME/bin:$PATH" ;;
    esac
fi

if [ -z "${BLOOD_CC:-}" ] && command -v clang >/dev/null 2>&1; then
    export BLOOD_CC="$(command -v clang)"
fi
