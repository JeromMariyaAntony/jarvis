@echo off
setlocal
title JARVIS
cd /d "%~dp0agent"

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  Setting up JARVIS for the first time. This takes a minute...
  set "PY=python"
  where py >nul 2>nul && set "PY=py -3"
  call %%PY%% -m venv .venv
  if errorlevel 1 goto :nopython
  ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo  Installing the Python packages failed. See the messages above.
    pause
    exit /b 1
  )
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo.
  echo  Paste your Anthropic API key after ANTHROPIC_API_KEY= in the Notepad window,
  echo  then save and close Notepad to continue.
  start /wait notepad ".env"
)

".venv\Scripts\python.exe" jarvis_agent.py
echo.
pause
exit /b 0

:nopython
echo  Python 3.10 or newer is required: https://www.python.org/downloads/
pause
exit /b 1
