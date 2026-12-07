@echo off
cd /d %~dp0
call .venv\Scripts\activate
python -m umurongo run %*
pause
