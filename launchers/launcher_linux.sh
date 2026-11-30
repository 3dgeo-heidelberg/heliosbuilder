#!/bin/bash
set -e

if [ "$#" -gt 0 ]; then
    blender_bin="$1"
else
    blender_bin="$(command -v blender || true)"
fi

if [ ! -x "$blender_bin" ]; then
    echo "Blender was not found. Usage: $0 /path/to/blender" >&2
    exit 1
fi

launcher_dir="$(cd "$(dirname "$0")" && pwd)"
exec "$blender_bin" --background --factory-startup --disable-autoexec -noaudio \
    --python-exit-code 1 --python "$launcher_dir/../src/wheels/launch_no_conda.py"
