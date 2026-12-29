@echo off
cd /d "%~dp0"
"%LOCALAPPDATA%\AntenyNEC\venv_0.4.4\Scripts\python.exe" -X utf8 test_regresji.py
pause
