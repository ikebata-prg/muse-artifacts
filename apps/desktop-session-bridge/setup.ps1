# Desktop Session Bridge - one-time setup (Windows PowerShell)
# Run once on the always-on desktop PC:
#   powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/ikebata-prg/muse-artifacts.git"
$CloneDir = Join-Path $env:USERPROFILE "muse-artifacts"
$TaskName = "MuseDesktopSessionBridge"

# 1) Clone the artifacts repo (skip if already cloned)
if (-not (Test-Path $CloneDir)) {
    git clone $RepoUrl $CloneDir
} else {
    Write-Host "Clone already exists: $CloneDir"
}

$Collector = Join-Path $CloneDir "apps\desktop-session-bridge\collect_sessions.py"
if (-not (Test-Path $Collector)) {
    throw "Collector not found: $Collector (pull the latest muse-artifacts first)"
}

# 2) Find Python (py launcher preferred)
$Python = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
else { throw "Python not found. Install Python 3 and re-run." }

# 3) Run once now to verify collection + push
& $Python $Collector

# 4) Register a scheduled task: every 5 minutes
$Action = New-ScheduledTaskAction -Execute $Python -Argument "`"$Collector`""
$Trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null

Write-Host ""
Write-Host "Setup complete. Task '$TaskName' runs the collector every 5 minutes."
Write-Host "To stop: Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
