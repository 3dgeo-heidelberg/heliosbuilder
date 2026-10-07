@echo off
setlocal

set "DIR=%~dp0"

call conda env create -f "%DIR%environment_blender_5p0.yaml"
if errorlevel 1 exit /b 1

set "WHEEL_DIR=%TEMP%\heliosbuilder-wheel-%RANDOM%-%RANDOM%"
set "WHEEL_FILE=%WHEEL_DIR%\heliospp-3.0.0a3.dev170+ge2f45bcb3-cp311-cp311-win_amd64.whl"
mkdir "%WHEEL_DIR%"
if errorlevel 1 exit /b 1

curl --fail --location --output "%WHEEL_FILE%" "https://heibox.uni-heidelberg.de/f/745243d6a008406e9c3c/?dl=1"
if errorlevel 1 goto download_failed

conda run -n heliosbuilder311 python -m pip install "%WHEEL_FILE%"
set "INSTALL_RESULT=%ERRORLEVEL%"
goto cleanup

:download_failed
set "INSTALL_RESULT=1"

:cleanup
if exist "%WHEEL_FILE%" del "%WHEEL_FILE%"
rmdir "%WHEEL_DIR%"
exit /b %INSTALL_RESULT%
