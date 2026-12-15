@echo off
setlocal
cd /d "%~dp0"

set "SOLIZAC_BACKEND=gemini"
set "SOLIZAC_GEMINI_MODEL=gemini-3.8-flash"
set "PYTHONIOENCODING=utf-8"

if exist "D:\AI\venv\Scripts\python.exe" (
  set "PYTHON=D:\AI\venv\Scripts\python.exe"
) else (
  set "PYTHON=python"
)

echo.
echo   Solizac AI - local permissioned assistant prototype
echo   http://127.0.0.1:8765
echo.
echo   Press Ctrl+C to stop. No real messages, contacts or device data are used.
echo.

start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/'"
"%PYTHON%" -m prototype

if errorlevel 1 (
  echo.
  echo Solizac could not start. Check that the Python environment has FastAPI and uvicorn.
  pause
)
