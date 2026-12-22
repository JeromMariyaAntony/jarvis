@echo off
cd /d "%~dp0"
if not exist "agent\.venv\Scripts\pythonw.exe" (
  echo  Run start-jarvis.bat once first, so JARVIS is set up.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install-autostart.ps1"
pause
