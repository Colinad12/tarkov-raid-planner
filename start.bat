@echo off
setlocal
cd /d "%~dp0"
title Tarkov Raid-Planer

rem Python suchen: erst das mitgelieferte (Ordner python), dann ein installiertes. Kein Admin, kein Installer.
rem Wichtig: Keine Klammerbloecke mit Text darin, eine Klammer im echo beendet sonst den Block.
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if defined PY goto run

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto run

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto run

echo.
echo Python wurde nicht gefunden.
echo Der Planer kann ein portables Python von python.org in den Ordner "python" laden.
echo Es ist etwa 11 MB gross, es wird nichts installiert und es sind keine Admin-Rechte noetig.
echo.
choice /c JN /n /m "Jetzt herunterladen? [J/N] "
if errorlevel 2 goto abort
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\get-python.ps1" -Target "%~dp0python"
if errorlevel 1 goto downloadfailed
set "PY=python\python.exe"
goto run

:abort
echo.
echo Abgebrochen. Installiere Python 3.9 oder neuer von python.org und starte erneut.
pause
exit /b 1

:downloadfailed
echo.
echo Der Download ist fehlgeschlagen. Pruefe die Internetverbindung oder installiere Python von python.org.
pause
exit /b 1

:run
%PY% "%~dp0server.py" %*
if errorlevel 1 goto crashed
exit /b 0

:crashed
echo.
echo Der Planer wurde mit einem Fehler beendet, die Meldung steht oben.
pause
exit /b 1
