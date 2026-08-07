#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ENV_NAME="${HELIOS_CONDA_ENV:-heliosbuilder}"
BLENDER_COMMAND="${BLENDER_BIN:-blender}"

cd "$SCRIPT_DIR"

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
        "import bpy; print(f'HELIOS_SETUP={bpy.app.version[0]}.{bpy.app.version[1]}')"
)"; then
    printf 'Error: Blender could not be started to detect its version.\n' >&2
    exit 1
fi

BLENDER_VERSION="$(
    printf '%s\n' "$BLENDER_INFO" \
        | sed -n 's/^HELIOS_SETUP=//p' \
        | tail -n 1
)"

case "$BLENDER_VERSION" in
    5.0)
        ENV_FILE="$SCRIPT_DIR/src/wheels/environment_blender_5.0.yaml"
        ;;
    5.1|5.2)
        ENV_FILE="$SCRIPT_DIR/src/wheels/environment_blender_5.1_5.2.yaml"
        ;;
    *)
        printf 'Error: Blender %s is unsupported. Expected Blender 5.0, 5.1, or 5.2.\n' \
            "${BLENDER_VERSION:-unknown}" >&2
        exit 1
        ;;
esac

if [[ "$(uname -s)" != "Linux" || "$(uname -m)" != "x86_64" ]]; then
    printf 'Error: The bundled HELIOS wheel requires 64-bit x86 Linux.\n' >&2
    exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
    printf 'Error: Environment file not found: %s\n' "$ENV_FILE" >&2
    exit 1
fi

printf 'Blender %s detected; configuring conda environment %s from %s.\n' \
    "$BLENDER_VERSION" "$ENV_NAME" "$(basename "$ENV_FILE")"

if conda_clean env list | awk -v name="$ENV_NAME" '$1 == name { found = 1 } END { exit !found }'; then
    conda_clean env update --name "$ENV_NAME" --file "$ENV_FILE"
else
    conda_clean env create --yes --name "$ENV_NAME" --file "$ENV_FILE"
fi

if ! SITE_PACKAGES="$(
    conda_clean run --name "$ENV_NAME" -- \
        env -u PYTHONPATH python -c \
        'import sysconfig; print(sysconfig.get_paths()["purelib"])' \
        | tail -n 1
)"; then
    printf 'Error: Could not inspect conda environment %s.\n' "$ENV_NAME" >&2
    exit 1
fi

if [[ -z "$SITE_PACKAGES" || ! -d "$SITE_PACKAGES" ]]; then
    printf 'Error: Could not determine conda site-packages directory.\n' >&2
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
