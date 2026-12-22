@echo off
setlocal
cd /d "%~dp0"
title Tarkov Raid-Planer

rem Python suchen: erst das mitgelieferte (python\), dann ein installiertes. Kein Admin, kein Installer.
set "PY="
if exist "python\python.exe" set "PY=python\python.exe"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >nul 2>nul
  if not errorlevel 1 set "PY=py -3"
)

if not defined PY (
  echo.
  echo Python wurde nicht gefunden.
  echo Der Planer kann ein portables Python (ca. 11 MB, von python.org) in den Ordner "python" laden.
  echo Es wird nichts installiert und es sind keine Admin-Rechte noetig.
  echo.
  choice /c JN /n /m "Jetzt herunterladen? [J/N] "
  if errorlevel 2 (
    echo Abgebrochen. Installiere Python 3.9 oder neuer von python.org und starte erneut.
    pause
    exit /b 1
  )
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\get-python.ps1" -Target "%~dp0python"
  if errorlevel 1 (
    echo Der Download ist fehlgeschlagen.
    pause
    exit /b 1
  )
  set "PY=python\python.exe"
)

%PY% "%~dp0server.py" %*
if errorlevel 1 pause
