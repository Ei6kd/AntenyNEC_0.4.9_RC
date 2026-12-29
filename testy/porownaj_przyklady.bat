@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\AntenyNEC\venv_0.4.4\Scripts\python.exe"
if not exist "%PY%" goto brak
echo Test dokladnosci: porownanie z silnikiem 4nec2 i wynikami MMANA. Zwykle 1-3 minuty.
echo Po tescie otworzy sie przegladarka wykresow z przyciskiem Odtwarzaj / Pauza.
"%PY%" -X utf8 porownaj_przyklady.py
if errorlevel 2 goto koniec
"%PY%" -X utf8 przeglad.py
:koniec
pause
exit /b
:brak
echo Najpierw uruchom raz uruchom.bat w folderze programu.
pause
