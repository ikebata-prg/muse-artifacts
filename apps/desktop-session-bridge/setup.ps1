# Desktop Session Bridge - one-time setup (Windows PowerShell)
# Run once on the always-on desktop PC:
#   powershell -ExecutionPolicy Bypass -File setup.ps1
# Re-running is safe: it pulls the latest bridge and re-registers tasks.
$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/ikebata-prg/muse-artifacts.git"
$CloneDir = Join-Path $env:USERPROFILE "muse-artifacts"

# 1) Clone or update the artifacts repo
if (-not (Test-Path $CloneDir)) {
    git clone $RepoUrl $CloneDir
} else {
    git -C $CloneDir pull --rebase
}

$BridgeDir = Join-Path $CloneDir "apps\desktop-session-bridge"
$Collector = Join-Path $BridgeDir "collect_sessions.py"
$Runner = Join-Path $BridgeDir "run_jobs.py"
if (-not (Test-Path $Collector)) { throw "Collector not found: $Collector" }
if (-not (Test-Path $Runner)) { throw "Runner not found: $Runner" }

# 2) Find Python (py launcher preferred)
$Python = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
else { throw "Python not found. Install Python 3 and re-run." }

# 3) Run the collector once now to verify collection + push
& $Python $Collector

# 4) Register scheduled tasks
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

$Action1 = New-ScheduledTaskAction -Execute $Python -Argument "`"$Collector`""
$Trigger1 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "MuseDesktopSessionBridge" -Action $Action1 -Trigger $Trigger1 -Settings $Settings -Force | Out-Null

$Action2 = New-ScheduledTaskAction -Execute $Python -Argument "`"$Runner`""
$Trigger2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "MuseDesktopJobRunner" -Action $Action2 -Trigger $Trigger2 -Settings $Settings -Force | Out-Null

Write-Host ""
Write-Host "Setup complete."
Write-Host "  MuseDesktopSessionBridge : collector every 5 minutes"
Write-Host "  MuseDesktopJobRunner     : job runner every 1 minute (runs only jobs Muse marked approved after your approval)"
Write-Host "To stop: Unregister-ScheduledTask -TaskName MuseDesktopSessionBridge -Confirm:`$false ; Unregister-ScheduledTask -TaskName MuseDesktopJobRunner -Confirm:`$false"
