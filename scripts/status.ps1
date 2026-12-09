$ErrorActionPreference = "SilentlyContinue"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DataRoot = "D:\AI\personal-ai-data"
$PointerPath = Join-Path $DataRoot "runs\LATEST.json"

if (-not (Test-Path $PointerPath)) {
    Write-Host "No overnight run has been started yet."
    exit 0
}

$Pointer = Get-Content $PointerPath -Raw | ConvertFrom-Json
$RunRoot = $Pointer.run_root
$StatePath = Join-Path $RunRoot "state.json"
$State = Get-Content $StatePath -Raw | ConvertFrom-Json

Write-Host ""
Write-Host "Overnight run: $($Pointer.overnight_id)"
Write-Host "Status       : $($State.status)"
Write-Host "Started      : $($State.started_at)"
Write-Host "Deadline     : $($State.deadline_at)"
if ($State.current_step) {
    Write-Host "Current step : $($State.current_step)"
}
Write-Host "Run root     : $RunRoot"
Write-Host ""
Write-Host "Steps:"
foreach ($Step in $State.steps) {
    $Seconds = if ($null -ne $Step.seconds) { [math]::Round($Step.seconds, 0) } else { "..." }
    Write-Host ("  {0,-24} {1,-10} {2,8}s" -f $Step.name, $Step.status, $Seconds)
}

$Report = Join-Path $ProjectRoot "reports\MORNING_REPORT.md"
if (Test-Path $Report) {
    Write-Host ""
    Write-Host "Morning report: $Report"
}

$PidFile = Join-Path $ProjectRoot "overnight.pid"
if (Test-Path $PidFile) {
    $RunPid = Get-Content $PidFile | Select-Object -First 1
    $Process = Get-Process -Id ([int]$RunPid) -ErrorAction SilentlyContinue
    if ($Process) {
        Write-Host "Process      : PID $RunPid (running)"
    } else {
        Write-Host "Process      : not running"
    }
}
Write-Host ""
