@echo off
setlocal

set "DIR=%~dp0"

call conda env create -f "%DIR%environment_blender_5p0.yaml"

for %%F in ("%DIR%heliospp-*cp311*win_amd64.whl") do (
    conda run -n heliosbuilder311 python -m pip install "%%F"
)
