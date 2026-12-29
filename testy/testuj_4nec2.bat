@echo off
cd /d "%~dp0"
echo To potrwa kilka minut.
"%LOCALAPPDATA%\AntenyNEC\venv_0.4.4\Scripts\python.exe" -X utf8 porownaj_z_4nec2.py %*
pause
