#!/usr/bin/env bash

$env:PYTHONPATH = python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])'
blender --python-use-system-env
