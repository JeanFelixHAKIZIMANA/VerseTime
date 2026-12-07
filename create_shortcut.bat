@echo off
rem Puts an "Umurongo" icon on the Desktop. Double-click that icon on Sunday:
rem it starts the app offline, opens the projector screen full screen on the
rem second display and starts listening.
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Umurongo.lnk')); $s.TargetPath='%~dp0start.bat'; $s.Arguments='--projector --offline --listen'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.IconLocation=$env:SystemRoot+'\System32\imageres.dll,109'; $s.Description='Umurongo: Bible verses on the projector'; $s.Save()"
if errorlevel 1 (echo Could not create the shortcut.) else (echo Done: double-click "Umurongo" on your Desktop.)
pause
