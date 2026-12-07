@echo off
cd /d %~dp0
if not exist ".venv\Scripts\python.exe" (
  echo The app is not installed yet. Double-click install.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m umurongo run %*
pause
