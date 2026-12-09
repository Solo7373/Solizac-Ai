param(
    [int]$DurationMinutes = 210,
    [switch]$NoBranches,
    [switch]$Foreground
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = "D:\AI\venv\Scripts\python.exe"
$DataRoot = "D:\AI\personal-ai-data"
$LogDir = Join-Path $DataRoot "launcher"
$PidFile = Join-Path $ProjectRoot "overnight.pid"

if (-not (Test-Path $Python)) {
    throw "Python environment not found at $Python. Run the setup in README.md first."
}

if (Test-Path $PidFile) {
    $oldPid = Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($oldPid) {
        $existing = Get-Process -Id ([int]$oldPid) -ErrorAction SilentlyContinue
        if ($existing) {
            Write-Host "An overnight run is already active (PID $oldPid)."
            Write-Host "Use scripts\status.ps1 to inspect it."
            exit 0
        }
    }
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$StdOut = Join-Path $LogDir "stdout-$Stamp.log"
$StdErr = Join-Path $LogDir "stderr-$Stamp.log"
$Arguments = @("-u", "src\orchestrate.py", "--duration-minutes", "$DurationMinutes")
if ($NoBranches) { $Arguments += "--no-branches" }

Write-Host ""
Write-Host "Personal AI overnight run"
Write-Host "  Duration : $DurationMinutes minutes"
Write-Host "  Data     : $DataRoot"
Write-Host "  Report   : $(Join-Path $ProjectRoot 'reports\MORNING_REPORT.md')"
Write-Host ""
Write-Host "Keep the laptop plugged in and the lid open."
Write-Host "Windows idle sleep is suppressed by the running process."
Write-Host ""

if ($Foreground) {
    & $Python @Arguments
    exit $LASTEXITCODE
}

$process = Start-Process -FilePath $Python `
    -ArgumentList $Arguments `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $StdOut `
    -RedirectStandardError $StdErr `
    -PassThru

$process.Id | Set-Content -Encoding ASCII $PidFile
Start-Sleep -Seconds 3
$alive = Get-Process -Id $process.Id -ErrorAction SilentlyContinue
if (-not $alive) {
    Write-Host "The run exited immediately. See:"
    Write-Host "  $StdOut"
    Write-Host "  $StdErr"
    exit 1
}

Write-Host "Started overnight pipeline in the background (PID $($process.Id))."
Write-Host "State:  $DataRoot\runs\LATEST.json"
Write-Host "Status: pwsh -File .\scripts\status.ps1"
Write-Host ""

