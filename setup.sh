#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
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

conda_clean() {
    env -u PYTHONPATH "$CONDA_BIN" "$@"
}

if ! BLENDER_PATH="$(command -v "$BLENDER_COMMAND" 2>/dev/null)"; then
    printf 'Error: Blender was not found. Add it to PATH or set BLENDER_BIN.\n' >&2
    exit 1
fi

if ! BLENDER_INFO="$(
    env -u PYTHONPATH "$BLENDER_PATH" --factory-startup --background --python-expr \
        "import bpy, sys; print(f'HELIOS_SETUP={bpy.app.version[0]}|{sys.version_info.major}.{sys.version_info.minor}')"
)"; then
    printf 'Error: Blender could not be started to detect its Python version.\n' >&2
    exit 1
fi

SETUP_INFO="$(
    printf '%s\n' "$BLENDER_INFO" \
        | sed -n 's/^HELIOS_SETUP=//p' \
        | tail -n 1
)"
BLENDER_MAJOR="${SETUP_INFO%%|*}"
PYTHON_VERSION="${SETUP_INFO#*|}"

if [[ -z "$SETUP_INFO" || "$SETUP_INFO" != *"|"* ]]; then
    printf 'Error: Could not determine Blender compatibility information.\n' >&2
    exit 1
fi

if [[ "$BLENDER_MAJOR" != "5" ]]; then
    printf 'Error: Blender 5 is required; detected Blender major version %s.\n' \
        "$BLENDER_MAJOR" >&2
    exit 1
fi

case "$PYTHON_VERSION" in
    3.11)
        PYTHON_ABI="311"
        ;;
    3.13)
        PYTHON_ABI="313"
        ;;
    *)
        printf 'Error: Blender Python %s is unsupported. Expected 3.11 or 3.13.\n' \
            "$PYTHON_VERSION" >&2
        exit 1
        ;;
esac

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
    printf 'Error: The bundled HELIOS wheel requires 64-bit x86 Linux.\n' >&2
    exit 1
fi

ENV_FILE="$SCRIPT_DIR/src/wheels/environment_${PYTHON_ABI}.yaml"
shopt -s nullglob
WHEELS=(
    "$SCRIPT_DIR"/src/wheels/helios-*-cp"$PYTHON_ABI"-cp"$PYTHON_ABI"-manylinux_2_28_x86_64.whl
)
shopt -u nullglob

if [[ ! -f "$ENV_FILE" ]]; then
    printf 'Error: Environment file not found: %s\n' "$ENV_FILE" >&2
    exit 1
fi

if (( ${#WHEELS[@]} != 1 )); then
    printf 'Error: Expected exactly one HELIOS wheel for CPython %s, found %d.\n' \
        "$PYTHON_ABI" "${#WHEELS[@]}" >&2
    exit 1
fi
WHEEL="${WHEELS[0]}"

printf 'Blender uses Python %s; configuring conda environment %s.\n' \
    "$PYTHON_VERSION" "$ENV_NAME"

if conda_clean env list | awk -v name="$ENV_NAME" '$1 == name { found = 1 } END { exit !found }'; then
    conda_clean env update --name "$ENV_NAME" --file "$ENV_FILE"
else
    conda_clean env create --yes --name "$ENV_NAME" --file "$ENV_FILE"
fi

conda_clean run --name "$ENV_NAME" -- \
    env -u PYTHONPATH python -m pip install --upgrade "$WHEEL"

if ! ENVIRONMENT_INFO="$(
    conda_clean run --name "$ENV_NAME" -- \
        env -u PYTHONPATH python -c \
        'import sys, sysconfig; print("{}.{}|{}".format(sys.version_info.major, sys.version_info.minor, sysconfig.get_paths()["purelib"]))' \
        | tail -n 1
)"; then
    printf 'Error: Could not inspect conda environment %s.\n' "$ENV_NAME" >&2
    exit 1
fi

ENVIRONMENT_PYTHON="${ENVIRONMENT_INFO%%|*}"
SITE_PACKAGES="${ENVIRONMENT_INFO#*|}"

if [[ -z "$ENVIRONMENT_INFO" || "$ENVIRONMENT_INFO" != *"|"* || ! -d "$SITE_PACKAGES" ]]; then
    printf 'Error: Could not determine conda site-packages directory.\n' >&2
    exit 1
fi

if [[ "$ENVIRONMENT_PYTHON" != "$PYTHON_VERSION" ]]; then
    printf 'Error: Blender uses Python %s but conda environment %s uses Python %s.\n' \
        "$PYTHON_VERSION" "$ENV_NAME" "$ENVIRONMENT_PYTHON" >&2
    exit 1
fi

CONFIGURED_VARS="$(conda_clean env config vars list --name "$ENV_NAME")"
if grep -q '^PYTHONPATH[[:space:]]*=' <<<"$CONFIGURED_VARS"; then
    conda_clean env config vars unset --name "$ENV_NAME" PYTHONPATH
fi

conda_clean run --no-capture-output --name "$ENV_NAME" -- \
    env "PYTHONPATH=$SITE_PACKAGES" \
    "$BLENDER_PATH" --factory-startup --background --python-use-system-env --python-expr \
    "import helios; print(f'HELIOS++ import successful: {helios.__version__}')"

printf '\nSetup complete. Launch Blender with:\n  %s/launch_blender.sh\n' "$SCRIPT_DIR"
