@echo off
setlocal

set "DIR=%~dp0"

call conda env create -f "%DIR%environment_blender_5p1_5p2.yaml"

for %%F in ("%DIR%heliospp-*cp313*win_amd64.whl") do (
    conda run -n heliosbuilder313 python -m pip install "%%F"
)
