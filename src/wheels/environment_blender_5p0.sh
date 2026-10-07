#!/bin/bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

conda env create -f "$DIR/environment_blender_5p0.yaml"

conda run -n heliosbuilder311 python -m pip install "$DIR"/heliospp-*cp311*manylinux*x86_64.whl
