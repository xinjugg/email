@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title Email Code Monitor - LAN Server
set "PORT=8899"
set "MODE="

echo.
echo ============================================================
echo   Email verification code monitor - LAN mode
echo ============================================================
echo.

rem ---- Allow overriding the port:  start_lan.bat 9000 ----
if not "%~1"=="" set "PORT=%~1"

rem ---- Pick a sensible Python launcher ----
where python >nul 2>&1
if errorlevel 1 (
  where py >nul 2>&1
  if errorlevel 1 goto nopython
  set "PYCMD=py -3"
) else (
  set "PYCMD=python"
)

rem ---- Show every LAN address this machine has ----
echo   This machine's LAN address(es):
echo.
for /f "tokens=2 delims=:" %%A in ('ipconfig ^| findstr /C:"IPv4"') do (
  set "IP=%%A"
  set "IP=!IP: =!"
  if not "!IP!"=="" echo       http://!IP!:%PORT%/email_monitor.html
)
echo.
echo   Open one of the URLs above on any phone / tablet / PC
echo   that is on the SAME LAN (same Wi-Fi / router).
echo.
echo   Server binds to 0.0.0.0:%PORT%  (all network interfaces)
echo   Press Ctrl+C in this window to stop the server.
echo.

rem ---- Reminder about the firewall ----
echo   ------------------------------------------------------------
echo   If other devices cannot open the page, Windows Firewall is
echo   blocking it. Two ways to fix:
echo.
echo     a) When Windows pops up a "Allow access" dialog after this
echo        window opens, tick "Private networks" and click Allow.
echo.
echo     b) Or run allow_firewall.bat once as Administrator.
echo   ------------------------------------------------------------
echo.

rem ---- Wait a moment, then open the browser locally ----
start "" /min cmd /c "timeout /t 2 >nul & start "" http://127.0.0.1:%PORT%/email_monitor.html"

echo   Starting server...
echo.
%PYCMD% -m http.server %PORT% --bind 0.0.0.0 --directory "%~dp0"
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="9009" goto nopython
echo   Server stopped (exit code %RC%).
echo.
pause
exit /b %RC%

:nopython
echo [ERROR] Python was not found.
echo   Install Python from https://www.python.org/downloads/
echo   and tick "Add python.exe to PATH" during setup.
echo.
pause
exit /b 9009
