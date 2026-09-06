#!/usr/bin/env bash

PYTHONPATH=$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])') blender --python-use-system-env
