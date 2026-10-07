#!/bin/bash
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

conda env create -f "$DIR/environment_blender_5p1_5p2.yaml"

conda run -n heliosbuilder313 pip install "$DIR"/heliospp*cp313*manylinux*x86_64.whl
