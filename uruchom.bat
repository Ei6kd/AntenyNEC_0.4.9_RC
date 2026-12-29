@echo off
setlocal
cd /d "%~dp0"
title AntenyNEC - wersja testowa
set "VENV=%LOCALAPPDATA%\AntenyNEC\venv_0.4.4"
if not exist "%~dp0instaluj.ps1" goto rozpakuj
if not exist "%~dp0anteny_gui.py" goto rozpakuj

rem Gotowe srodowisko: od razu start. Gdy czegos brakuje, instaluj.ps1 najpierw pyta uzytkownika o zgode.
if not exist "%VENV%\gotowe.txt" goto instaluj
"%VENV%\Scripts\python.exe" -c "import tkinter" >nul 2>&1 && goto start

:instaluj
echo Pierwsze uruchomienie. Za chwile otworzy sie okno z pytaniem o zgode na instalacje.
echo Na wolniejszym komputerze moze to potrwac do pol minuty.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0instaluj.ps1"
if errorlevel 2 exit /b 2
if errorlevel 1 goto nieudana
if not exist "%VENV%\gotowe.txt" goto nieudana

:start
echo Uruchamiam program. Za pierwszym razem moze to potrwac do minuty.
echo Nie zamykaj tego okna: tu pojawiaja sie komunikaty o bledach.
"%VENV%\Scripts\python.exe" "%~dp0anteny_gui.py" %*
if errorlevel 1 goto blad
exit /b 0

:rozpakuj
echo.
echo Brakuje plikow programu. Najpierw rozpakuj caly plik ZIP do zwyklego folderu,
echo a potem uruchom uruchom.bat z tego folderu.
pause
exit /b 1

:nieudana
echo.
echo Instalacja sie nie powiodla, program nie zostal uruchomiony.
echo Usun przyczyne podana w komunikacie i uruchom ten plik ponownie.
pause
exit /b 1

:blad
echo.
echo Wystapil blad. Skopiuj powyzszy tekst i dolacz go do zgloszenia, bez danych, ktorych nie chcesz podawac.
pause
exit /b 1
