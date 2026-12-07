@echo off
REM One-time setup on Windows. Needs internet once.
setlocal
cd /d %~dp0
set "PY="

REM 1) find an existing Python 3.10+
where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>nul && set "PY=py -3"
if not defined PY for %%V in (313 312 311 310) do if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"

REM 2) none found: install Python 3.12 with winget (built into Windows 10/11)
if not defined PY (
  echo Python not found. Installing Python 3.12 ...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo.
  echo Could not install Python automatically.
  echo Please install Python 3.12 from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^),
  echo then run install.bat again.
  pause
  exit /b 1
)

echo Using Python: %PY%
"%PY%" -m venv .venv 2>nul || %PY% -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  echo Could not create the virtual environment.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Some packages failed to install. Send a screenshot of the error.
  pause
  exit /b 1
)
echo.
call create_shortcut.bat
echo.
echo Done. Use the Umurongo icon on your Desktop, or double-click start.bat
pause
