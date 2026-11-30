@echo off
setlocal

set "BLENDER_BIN=%~1"
if not defined BLENDER_BIN (
    for /f "delims=" %%I in ('where blender.exe 2^>nul') do (
        if not defined BLENDER_BIN set "BLENDER_BIN=%%I"
    )
)
if not defined BLENDER_BIN (
    for %%V in (5.2 5.1 5.0) do (
        if not defined BLENDER_BIN if exist "%ProgramFiles%\Blender Foundation\Blender %%V\blender.exe" (
            set "BLENDER_BIN=%ProgramFiles%\Blender Foundation\Blender %%V\blender.exe"
        )
    )
)

if not exist "%BLENDER_BIN%" (
    echo Blender was not found. Usage: %~nx0 "C:\path\to\blender.exe"
    exit /b 1
)

"%BLENDER_BIN%" --background --factory-startup --disable-autoexec -noaudio ^
    --python-exit-code 1 --python "%~dp0..\src\wheels\launch_no_conda.py"
exit /b %ERRORLEVEL%
