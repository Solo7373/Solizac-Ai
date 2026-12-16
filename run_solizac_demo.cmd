@echo off
setlocal
cd /d "%~dp0"

set "SOLIZAC_PROVIDER=demo"
set "SOLIZAC_DEMO_ACCESS=1"
set "SOLIZAC_DEV_LOGIN=0"
set "PYTHONIOENCODING=utf-8"

if exist "D:\AI\venv\Scripts\python.exe" (
  set "PYTHON=D:\AI\venv\Scripts\python.exe"
) else (
  set "PYTHON=python"
)

echo.
echo   Solizac AI - free guest demo (no sign-in)
echo   http://127.0.0.1:8765
echo.
echo   No email, API key or payment is needed. Guest workspaces and
echo   their sample data are disposable.
echo.
echo   Press Ctrl+C to stop.
echo.

start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/'"
"%PYTHON%" -m prototype

if errorlevel 1 (
  echo.
  echo Solizac could not start. Check that the Python environment has FastAPI and uvicorn.
  pause
)
