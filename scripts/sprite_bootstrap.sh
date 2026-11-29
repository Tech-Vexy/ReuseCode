#!/usr/bin/env sh
#
# sprite_bootstrap.sh — bootstrap ReuseCode inside a Fly Sprite.
#
# Usage:
#   REUSECODE_GITHUB_GATEWAY_URL="https://<gateway-host>" \
#       sh scripts/sprite_bootstrap.sh
#
#   # or copy it into the Sprite and run it directly:
#   chmod +x scripts/sprite_bootstrap.sh && ./scripts/sprite_bootstrap.sh
#
# What it does:
#   1. Ensures a Python >= 3.12 interpreter is available.
#   2. Ensures `uv` is installed (installs it with pip if missing).
#   3. Creates (or reuses) a virtual environment and installs the package with
#      the `agent` extra (editable).
#   4. Runs `reusecode verify`, which probes the Sprites GitHub Connector
#      gateway. If REUSECODE_GITHUB_GATEWAY_URL is unset it prints a clear
#      message and exits non-zero.
#
# It is idempotent and fully non-interactive: re-running it is safe.
#
# NOTE: this file is intended to be executable:
#   chmod +x scripts/sprite_bootstrap.sh

set -euo pipefail

# --- Resolve the project root (parent of this script's directory) -----------
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
cd "$PROJECT_ROOT"

VENV_DIR="${REUSECODE_VENV:-$PROJECT_ROOT/.venv}"

log() { printf '%s\n' "[bootstrap] $*"; }
die() { printf '%s\n' "[bootstrap] error: $*" >&2; exit 1; }

# --- 1. Python >= 3.12 ------------------------------------------------------
PYTHON_BIN=""
for candidate in python3.12 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 12) else 1)' 2>/dev/null; then
            PYTHON_BIN=$(command -v "$candidate")
            break
        fi
    fi
done
[ -n "$PYTHON_BIN" ] || die "Python >= 3.12 is required but was not found. Install it (e.g. apt-get install python3.12) and re-run."
log "using Python: $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"

# --- 2. uv ------------------------------------------------------------------
if ! command -v uv >/dev/null 2>&1; then
    log "uv not found; installing it with pip"
    "$PYTHON_BIN" -m pip install --user --quiet uv \
        || die "failed to install uv; install it manually (https://docs.astral.sh/uv/) and re-run"
    # Make the user-level bin directory available for this session.
    USER_BIN=$("$PYTHON_BIN" -c 'import site; print(site.USER_BASE + "/bin")' 2>/dev/null || true)
    if [ -n "$USER_BIN" ]; then
        PATH="$USER_BIN:$PATH"
        export PATH
    fi
fi
command -v uv >/dev/null 2>&1 || die "uv is still unavailable after the install attempt"
log "using uv: $(command -v uv)"

# --- 3. Virtual environment + install ---------------------------------------
if [ ! -d "$VENV_DIR" ]; then
    log "creating virtual environment at $VENV_DIR"
    uv venv --python "$PYTHON_BIN" "$VENV_DIR"
else
    log "reusing existing virtual environment at $VENV_DIR"
fi

# Activate via environment variables (robust under `set -u`).
VIRTUAL_ENV="$VENV_DIR"
export VIRTUAL_ENV
PATH="$VENV_DIR/bin:$PATH"
export PATH

log "installing reusecode[agent] (editable)"
uv pip install -e ".[agent]"

# --- 4. Verify the GitHub connector -----------------------------------------
# Inside a Sprite the connector gateway is auto-discovered via
# /v1/gateway/list, so REUSECODE_GITHUB_GATEWAY_URL is optional. When it *is*
# set (e.g. running outside a Sprite), reusecode verify probes that URL.
if [ -z "${REUSECODE_GITHUB_GATEWAY_URL:-}" ]; then
    log "REUSECODE_GITHUB_GATEWAY_URL not set; will try gateway auto-discovery (works inside a Sprite)."
fi

log "probing the GitHub connector..."
if reusecode verify; then
    log "connector probe passed."
else
    log "warning: connector probe did not pass - check that a GitHub connector is granted to this Sprite"
    log "(Sprites dashboard -> Connectors -> access policy) and re-run 'reusecode verify'."
fi

log "done."
