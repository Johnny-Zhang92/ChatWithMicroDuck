@echo off
setlocal
title Microduck Voice

set "ROOT=%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

if not exist "%ROOT%backend\.env" (
    echo.
    echo backend\.env is missing.
    echo Copy backend\.env.example to backend\.env and fill in:
    echo   DASHSCOPE_API_KEY, QWEN_WORKSPACE_ID, MICRODUCK_DEVICE_TOKEN
    echo For an offline mock-only run, set AI_PROVIDER=mock.
    echo.
    pause
    exit /b 1
)

cd /d "%ROOT%backend"
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%open_browser.ps1"
"%ROOT%runtime\python\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000

if errorlevel 1 (
    echo.
    echo The server exited with an error. Check the console output above.
    pause
)
endlocal
