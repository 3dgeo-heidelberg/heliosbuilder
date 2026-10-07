#!/bin/bash
set -e

source "$(conda info --base)/etc/profile.d/conda.sh"

# Use path given as argument, otherwise Blender from PATH
BLENDER_BIN="${1:-$(command -v blender || true)}"

if [ -z "$BLENDER_BIN" ]; then
    echo "Blender was not found."
    echo "Usage: ./launch_blender_linux.sh /path/to/blender"
    exit 1
fi

# Detect Blender's Python version
PYTHON_VERSION=$(
    "$BLENDER_BIN" --background \
        --python-expr 'import sys; print(f"HB_PY={sys.version_info.major}.{sys.version_info.minor}")' \
        2>/dev/null |
    grep "HB_PY=" |
    cut -d= -f2
)

case "$PYTHON_VERSION" in
    3.11)
        ENV_NAME="heliosbuilder311"
        ;;
    3.13)
        ENV_NAME="heliosbuilder313"
        ;;
    *)
        echo "Unsupported Blender Python version: $PYTHON_VERSION"
        exit 1
        ;;
esac

echo "Blender Python: $PYTHON_VERSION"
echo "Using Conda environment: $ENV_NAME"

conda activate "$ENV_NAME"

export PYTHONPATH="$CONDA_PREFIX/lib/python${PYTHON_VERSION}/site-packages"
export LD_LIBRARY_PATH="$CONDA_PREFIX/lib:${LD_LIBRARY_PATH:-}"

exec "$BLENDER_BIN" --python-use-system-env
