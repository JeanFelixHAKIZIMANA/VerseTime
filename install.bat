@echo off
REM One-time setup on Windows. Needs internet once; afterwards everything runs offline.
cd /d %~dp0
where py >nul 2>nul || (echo Install Python 3.10+ from python.org first & pause & exit /b 1)
py -3 -m venv .venv
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
echo.
echo Done. Next: import a Bible (see README) and run start.bat
pause
