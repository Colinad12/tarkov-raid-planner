@echo off
setlocal
cd /d "%~dp0"
title Tarkov Raid Planner

rem Find Python: first the bundled one (folder python), then an installed one. No admin rights, no installer.
rem Important: no parenthesis blocks with text in them, a parenthesis inside echo would end the block early.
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
echo Python was not found.
echo The planner can download a portable Python from python.org into the folder "python".
echo It is about 11 MB, nothing gets installed and no admin rights are needed.
echo.
choice /c YN /n /m "Download it now? [Y/N] "
if errorlevel 2 goto abort
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\get-python.ps1" -Target "%~dp0python"
if errorlevel 1 goto downloadfailed
set "PY=python\python.exe"
goto run

:abort
echo.
echo Cancelled. Install Python 3.9 or newer from python.org and start again.
pause
exit /b 1

:downloadfailed
echo.
echo The download failed. Check your internet connection or install Python from python.org.
pause
exit /b 1

:run
%PY% "%~dp0server.py" %*
if errorlevel 1 goto crashed
exit /b 0

:crashed
echo.
echo The planner stopped with an error, the message is shown above.
pause
exit /b 1
