@echo off
setlocal
cd /d "%~dp0"

set "SOLIZAC_PROVIDER=gemini"
set "SOLIZAC_GEMINI_MODEL=gemini-3.8-flash"
set "PYTHONIOENCODING=utf-8"

if exist "D:\AI\venv\Scripts\python.exe" (
  set "PYTHON=D:\AI\venv\Scripts\python.exe"
) else (
  set "PYTHON=python"
)

echo.
echo   Solizac AI - local teacher mode
echo   URL: http://127.0.0.1:8765
echo.
echo   Enter your Gemini API key at the hidden prompt.
echo   It is kept only in this window and never saved to disk.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "$busy = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue; if ($busy) { Write-Host 'Port 8765 is already in use. Close the existing Solizac server window, then run this again.'; exit 1 }; $s = Read-Host 'Paste new Gemini API key (hidden)' -AsSecureString; $env:SOLIZAC_GEMINI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringUni([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)); if ([string]::IsNullOrWhiteSpace($env:SOLIZAC_GEMINI_API_KEY)) { Write-Host 'No key entered. Nothing started.'; exit 1 }; Start-Job { Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765/' } | Out-Null; & '%PYTHON%' -m prototype"

if errorlevel 1 (
  echo.
  echo Solizac could not start. Close any other Solizac server on port 8765,
  echo enter a key at the prompt, and check that FastAPI and uvicorn are installed.
  pause
)
