param([switch]$Force)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $ProjectRoot "overnight.pid"
$Python = "D:\AI\venv\Scripts\python.exe"

if (-not (Test-Path $PidFile)) {
    Write-Host "No overnight PID file found."
    exit 0
}
$RunPid = Get-Content $PidFile | Select-Object -First 1
$Process = Get-Process -Id ([int]$RunPid) -ErrorAction SilentlyContinue
if (-not $Process) {
    Write-Host "The recorded process is not running."
    exit 0
}

if (-not $Force) {
    $answer = Read-Host "Stop the active overnight run (PID $RunPid)? Progress since the last checkpoint may be lost. [y/N]"
    if ($answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Not stopped."
        exit 0
    }
}

Write-Host "Stopping process tree rooted at PID $RunPid..."
taskkill /PID ([int]$RunPid) /T /F | Out-Null
Start-Sleep -Seconds 2

# The orchestrator's finally block cannot run after a forced stop, so build
# the report explicitly. The state remains "running"; the report says so.
if (Test-Path $Python) {
    & $Python src\report.py --run-root latest
}
Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Stopped. Check reports\MORNING_REPORT.md for the exact state."
