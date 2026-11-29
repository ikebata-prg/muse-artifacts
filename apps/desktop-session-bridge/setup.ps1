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

# 2) Find Python (py launcher preferred), then resolve the FULL path of
# python.exe. Task Scheduler cannot resolve a bare "py"/"python" that
# only exists on the interactive user's PATH (tasks fail with
# 0x80070002 "file not found"), so the tasks must use the full path.
$Python = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $Python = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = "python" }
else { throw "Python not found. Install Python 3 and re-run." }
$PythonExe = (& $Python -c "import sys; print(sys.executable)").Trim()
if (-not (Test-Path $PythonExe)) { throw "Could not resolve python.exe path: $PythonExe" }
Write-Host "Python: $PythonExe"
# Scheduled tasks use pythonw.exe (no console window). With python.exe
# the 1-minute runner task flashes a terminal window on every run.
$PythonwExe = Join-Path (Split-Path $PythonExe) "pythonw.exe"
if (-not (Test-Path $PythonwExe)) { $PythonwExe = $PythonExe }

# 3) Run the collector once now to verify collection + push
& $Python $Collector

# 4) Register scheduled tasks (full python path + bridge working dir)
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

$Action1 = New-ScheduledTaskAction -Execute $PythonwExe -Argument "`"$Collector`"" -WorkingDirectory $BridgeDir
$Trigger1 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "MuseDesktopSessionBridge" -Action $Action1 -Trigger $Trigger1 -Settings $Settings -Force | Out-Null

$Action2 = New-ScheduledTaskAction -Execute $PythonwExe -Argument "`"$Runner`"" -WorkingDirectory $BridgeDir
$Trigger2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
Register-ScheduledTask -TaskName "MuseDesktopJobRunner" -Action $Action2 -Trigger $Trigger2 -Settings $Settings -Force | Out-Null

# 5) Desktop launcher: double-click to continue the latest job session
# interactively on this PC (resume_latest.py reads the session id from
# the local jobs.json, so no id copying is needed).
$ResumeScript = Join-Path $BridgeDir "resume_latest.py"
if (Test-Path $ResumeScript) {
    $DesktopDir = [Environment]::GetFolderPath('Desktop')
    $Launcher = Join-Path $DesktopDir "セッションを続ける.bat"
    $BatBody = "@echo off`r`nchcp 65001 >nul`r`n`"$PythonExe`" `"$ResumeScript`"`r`nif errorlevel 1 pause`r`n"
    Set-Content -Path $Launcher -Value $BatBody -Encoding ASCII
    Write-Host "Desktop launcher created: $Launcher"
}

Write-Host ""
Write-Host "Setup complete."
Write-Host "  MuseDesktopSessionBridge : collector every 5 minutes"
Write-Host "  MuseDesktopJobRunner     : job runner every 1 minute (runs only jobs Muse marked approved after your approval)"
Write-Host "  Desktop \ セッションを続ける.bat : continue the latest job session on this PC"
Write-Host "To stop: Unregister-ScheduledTask -TaskName MuseDesktopSessionBridge -Confirm:`$false ; Unregister-ScheduledTask -TaskName MuseDesktopJobRunner -Confirm:`$false"
