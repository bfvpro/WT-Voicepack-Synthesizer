@echo off
setlocal
cd /d "%~dp0"

if not exist "wzf310\python.exe" (
  echo [ERROR] Missing wzf310\python.exe. Please copy the whole folder.
  pause
  exit /b 1
)

"wzf310\python.exe" launcher.py %*
pause
