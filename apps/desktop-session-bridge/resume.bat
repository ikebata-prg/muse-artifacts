@echo off
chcp 65001 >nul
rem Continue the latest Muse job session on this PC (interactive).
rem Normally created on the Desktop by setup.ps1; this copy works too.
set "SCRIPT=%~dp0resume_latest.py"
where py >nul 2>&1 && (py "%SCRIPT%" & goto :done)
where python >nul 2>&1 && (python "%SCRIPT%" & goto :done)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
  if exist "%%D\python.exe" ( "%%D\python.exe" "%SCRIPT%" & goto :done )
)
echo Python が見つかりませんでした。
pause
:done
if errorlevel 1 pause
