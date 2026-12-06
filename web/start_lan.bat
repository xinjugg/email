@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title Email Code Monitor - LAN Server

echo.
echo ============================================================
echo   Email verification code monitor - LAN mode
echo ============================================================
echo.

rem ---- Pick a sensible Python launcher ----
where python >nul 2>&1
if errorlevel 1 (
  where py >nul 2>&1
  if errorlevel 1 goto nopython
  set "PYCMD=py -3"
) else (
  set "PYCMD=python"
)

rem ---- Make sure the page is actually here ----
if not exist "%~dp0email_monitor.html" (
  echo [ERROR] email_monitor.html was not found in:
  echo         %~dp0
  echo.
  echo   start_lan.bat must stay in the same folder as email_monitor.html.
  echo.
  pause
  exit /b 1
)

rem ---- Choose the port ----
rem  Default 8899. If it is already taken (another instance, or a port
rem  left in a weird state), automatically move up until a free one is found.
set "PORT="
if not "%~1"=="" (
  set "PORT=%~1"
) else (
  set "TRY=8899"
  set /a TRIES=0
  :findport
  netstat -an | findstr /R /C:":!TRY! .*LISTENING" >nul 2>&1
  if errorlevel 1 (
    set "PORT=!TRY!"
  ) else (
    set /a TRIES+=1
    if !TRIES! GEQ 30 (
      echo [ERROR] Could not find a free port between 8899 and 8929.
      echo         Close other servers and try again, or pass a port:
      echo             start_lan.bat 9000
      echo.
      pause
      exit /b 1
    )
    set /a TRY+=1
    goto findport
  )
)

if not "%PORT%"=="8899" (
  echo   Note: port 8899 was busy, using %PORT% instead.
  echo.
)

rem ---- Show every LAN address this machine has ----
echo   This machine's LAN address(es):
echo.
set "FOUNDIP="
for /f "tokens=2 delims=:" %%A in ('ipconfig ^| findstr /C:"IPv4"') do (
  set "IP=%%A"
  set "IP=!IP: =!"
  if not "!IP!"=="" (
    set "FOUNDIP=1"
    echo       http://!IP!:%PORT%/email_monitor.html
  )
)
if not defined FOUNDIP echo       [no LAN IPv4 address found - check your network]
echo.
echo   Open one of the URLs above on any phone / tablet / PC
echo   that is on the SAME LAN (same Wi-Fi / router).
echo.
echo   Server binds to 0.0.0.0:%PORT%  (all network interfaces)
echo   Keep this window OPEN - closing it stops the server.
echo.

rem ---- Reminder about the firewall ----
echo   ------------------------------------------------------------
echo   If other devices cannot open the page, Windows Firewall is
echo   blocking it. Two ways to fix:
echo.
echo     a) When Windows pops up a "Allow access" dialog after this
echo        window opens, tick "Private networks" and click Allow.
echo.
echo     b) Or run allow_firewall.bat once as Administrator
echo        (pass the same port: allow_firewall.bat %PORT%).
echo   ------------------------------------------------------------
echo.

rem ---- Open the browser locally a moment later ----
start "" /min cmd /c "timeout /t 2 >nul & start "" http://127.0.0.1:%PORT%/email_monitor.html"

echo   Starting server on port %PORT% ...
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
