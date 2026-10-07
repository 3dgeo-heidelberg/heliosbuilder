#!/bin/bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

conda env create -f "$DIR/environment_blender_5p1_5p2.yaml"

WHEEL_DIR="$(mktemp -d)"
trap 'rm -f -- "$WHEEL_FILE"; rmdir -- "$WHEEL_DIR"' EXIT
WHEEL_FILE="$WHEEL_DIR/heliospp-3.0.0a3.dev170+ge2f45bcb3-cp313-cp313-manylinux_2_28_x86_64.whl"

curl --fail --location --output "$WHEEL_FILE" "https://heibox.uni-heidelberg.de/f/240f729832bf42a4b539/?dl=1"
conda run -n heliosbuilder313 python -m pip install "$WHEEL_FILE"
