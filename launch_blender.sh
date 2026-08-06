#!/usr/bin/env bash

set -euo pipefail

ENV_NAME="${HELIOS_CONDA_ENV:-blender-helios}"
BLENDER_COMMAND="${BLENDER_BIN:-blender}"

find_conda() {
    local candidate

    if [[ -n "${CONDA_EXE:-}" && -x "${CONDA_EXE}" ]]; then
        printf '%s\n' "${CONDA_EXE}"
        return
    fi

    if candidate="$(type -P conda 2>/dev/null)"; then
        printf '%s\n' "$candidate"
        return
    fi

    return 1
}

if ! CONDA_BIN="$(find_conda)"; then
    printf 'Error: conda was not found. Initialize conda or set CONDA_EXE.\n' >&2
    exit 1
fi

if ! BLENDER_PATH="$(command -v "$BLENDER_COMMAND" 2>/dev/null)"; then
    printf 'Error: Blender was not found. Add it to PATH or set BLENDER_BIN.\n' >&2
    exit 1
fi

if ! ENVIRONMENT_INFO="$(
    env -u PYTHONPATH "$CONDA_BIN" run --name "$ENV_NAME" -- \
        env -u PYTHONPATH python -c \
        'import helios, sys, sysconfig; print("{}.{}|{}".format(sys.version_info.major, sys.version_info.minor, sysconfig.get_paths()["purelib"]))' \
        2>/dev/null \
        | tail -n 1
)"; then
    printf 'Error: HELIOS++ is unavailable in conda environment %s. Run setup.sh first.\n' \
        "$ENV_NAME" >&2
    exit 1
fi

ENVIRONMENT_PYTHON="${ENVIRONMENT_INFO%%|*}"
SITE_PACKAGES="${ENVIRONMENT_INFO#*|}"

if [[ -z "$ENVIRONMENT_INFO" || "$ENVIRONMENT_INFO" != *"|"* || ! -d "$SITE_PACKAGES" ]]; then
    printf 'Error: Could not determine site-packages for conda environment %s.\n' \
        "$ENV_NAME" >&2
    exit 1
fi

if ! BLENDER_INFO="$(
    env -u PYTHONPATH "$BLENDER_PATH" --factory-startup --background --python-expr \
        "import sys; print(f'HELIOS_PYTHON={sys.version_info.major}.{sys.version_info.minor}')" \
        2>&1
)"; then
    printf '%s\n' "$BLENDER_INFO" >&2
    printf 'Error: Blender could not be started to detect its Python version.\n' >&2
    exit 1
fi

BLENDER_PYTHON="$(
    printf '%s\n' "$BLENDER_INFO" \
        | sed -n 's/^HELIOS_PYTHON=//p' \
        | tail -n 1
)"

if [[ -z "$BLENDER_PYTHON" ]]; then
    printf 'Error: Could not determine Blender Python version.\n' >&2
    exit 1
fi

if [[ "$BLENDER_PYTHON" != "$ENVIRONMENT_PYTHON" ]]; then
    printf 'Error: Blender uses Python %s but conda environment %s uses Python %s. Run setup.sh again.\n' \
        "$BLENDER_PYTHON" "$ENV_NAME" "$ENVIRONMENT_PYTHON" >&2
    exit 1
fi

exec env -u PYTHONPATH "$CONDA_BIN" run --no-capture-output --name "$ENV_NAME" -- \
    env "PYTHONPATH=$SITE_PACKAGES" \
    "$BLENDER_PATH" --python-use-system-env "$@"
