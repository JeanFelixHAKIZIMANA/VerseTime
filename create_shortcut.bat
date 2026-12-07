@echo off
rem Puts an "Umurongo" icon on the Desktop. Double-click that icon on Sunday:
rem it starts the app offline and opens the projector screen full screen on the
rem second display. Press "Tangira kumva" when the service starts.
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'Umurongo.lnk')); $s.TargetPath='%~dp0start.bat'; $s.Arguments='--projector --offline'; $s.WorkingDirectory='%~dp0'; $s.WindowStyle=7; $s.IconLocation='%~dp0umurongo\web\umurongo.ico,0'; $s.Description='Umurongo: Bible verses on the projector'; $s.Save()"
if errorlevel 1 (echo Could not create the shortcut.) else (echo Done: double-click "Umurongo" on your Desktop.)
pause
