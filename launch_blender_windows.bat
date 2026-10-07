@echo off
setlocal

REM Use path given as argument, otherwise Blender from PATH
if not "%~1"=="" (
    set "BLENDER_BIN=%~1"
) else (
    for /f "delims=" %%I in ('where blender.exe 2^>nul') do (
        if not defined BLENDER_BIN set "BLENDER_BIN=%%I"
    )
)

if not defined BLENDER_BIN (
    echo Blender was not found.
    echo Usage: launch_blender_windows.bat "C:\path\to\blender.exe"
    exit /b 1
)

REM Detect Blender's Python version
set "TMPFILE=%TEMP%\heliosbuilder_blender_python.txt"

"%BLENDER_BIN%" --background ^
    --python-expr "import sys; print(f'HB_PY={sys.version_info.major}.{sys.version_info.minor}')" ^
    > "%TMPFILE%" 2>nul

for /f "tokens=2 delims==" %%A in ('findstr "HB_PY=" "%TMPFILE%"') do (
    set "PYTHON_VERSION=%%A"
)

del "%TMPFILE%" >nul 2>&1

REM Select matching Conda environment
if "%PYTHON_VERSION%"=="3.11" (
    set "ENV_NAME=heliosbuilder311"
) else if "%PYTHON_VERSION%"=="3.13" (
    set "ENV_NAME=heliosbuilder313"
) else (
    echo Unsupported Blender Python version: %PYTHON_VERSION%
    exit /b 1
)

echo Blender Python: %PYTHON_VERSION%
echo Using Conda environment: %ENV_NAME%

call conda activate %ENV_NAME%
if errorlevel 1 (
    echo Error: Could not activate Conda environment %ENV_NAME%.
    echo Run the matching environment setup script first.
    exit /b 1
)

set "PYTHONPATH=%CONDA_PREFIX%\Lib\site-packages"
set "PATH=%CONDA_PREFIX%\Library\bin;%CONDA_PREFIX%\Scripts;%PATH%"

"%BLENDER_BIN%" --python-use-system-env
