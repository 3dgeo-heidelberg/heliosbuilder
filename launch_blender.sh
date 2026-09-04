#!/usr/bin/env bash

set -euo pipefail

ENV_NAME="${HELIOS_CONDA_ENV:-heliosbuilder}"
BLENDER_COMMAND="${BLENDER_BIN:-blender52}"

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
    env -u PYTHONPATH "$CONDA_BIN" run --name "$ENV_NAME" \
        env -u PYTHONPATH python -c \
        'import helios, sysconfig; print("HELIOS_SITE=" + sysconfig.get_paths()["purelib"])' \
        2>&1
)"; then
    printf '%s\n' "$ENVIRONMENT_INFO" >&2
    printf 'Error: HELIOS++ is unavailable in conda environment %s. Run setup.sh first.\n' \
        "$ENV_NAME" >&2
    exit 1
fi

SITE_PACKAGES="$(
    printf '%s\n' "$ENVIRONMENT_INFO" \
        | sed -n 's/^HELIOS_SITE=//p' \
        | tail -n 1
)"

if [[ -z "$SITE_PACKAGES" || ! -d "$SITE_PACKAGES" ]]; then
    printf '%s\n' "$ENVIRONMENT_INFO" >&2
    printf 'Error: Could not determine site-packages for conda environment %s.\n' \
        "$ENV_NAME" >&2
    exit 1
fi

exec env -u PYTHONPATH "$CONDA_BIN" run --no-capture-output --name "$ENV_NAME" \
    env "PYTHONPATH=$SITE_PACKAGES" \
    "$BLENDER_PATH" --python-use-system-env "$@"
