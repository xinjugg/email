@echo off
setlocal
cd /d "%~dp0"

title Email Code Monitor - LAN Server

rem ---- Pick a Python launcher ----
set "PYCMD="
where python >nul 2>&1
if not errorlevel 1 set "PYCMD=python"
if not defined PYCMD (
  where py >nul 2>&1
  if not errorlevel 1 set "PYCMD=py -3"
)
if not defined PYCMD goto nopython

rem ---- Sanity check: the launcher and the page must sit together ----
if not exist "%~dp0serve_lan.py" (
  echo [ERROR] serve_lan.py not found in:
  echo         %~dp0
  echo.
  echo   Keep start_lan.bat, serve_lan.py and email_monitor.html together.
  echo.
  pause
  exit /b 1
)
if not exist "%~dp0email_monitor.html" (
  echo [ERROR] email_monitor.html not found in:
  echo         %~dp0
  echo.
  pause
  exit /b 1
)

echo.
rem ---- Optional first argument = starting port ----
if "%~1"=="" (
  %PYCMD% -u "%~dp0serve_lan.py"
) else (
  %PYCMD% -u "%~dp0serve_lan.py" %~1
)
set "RC=%ERRORLEVEL%"

echo.
echo   Server stopped ^(exit code %RC%^).
echo.
pause
exit /b %RC%

:nopython
echo.
echo [ERROR] Python was not found.
echo.
echo   Install Python from https://www.python.org/downloads/
echo   and tick "Add python.exe to PATH" during setup.
echo.
pause
exit /b 9009
