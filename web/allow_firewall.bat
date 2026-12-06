@echo off
setlocal
cd /d "%~dp0"

set "PORT=8899"
if not "%~1"=="" set "PORT=%~1"
set "RULE=Email Code Monitor (port %PORT%)"

echo.
echo ============================================================
echo   Allow LAN devices to reach the monitor (port %PORT%)
echo ============================================================
echo.

rem ---- Must be Administrator ----
net session >nul 2>&1
if errorlevel 1 (
  echo [ERROR] This script must be run as Administrator.
  echo.
  echo   Right-click allow_firewall.bat  ->  "Run as administrator"
  echo.
  pause
  exit /b 1
)

echo   Adding inbound rule: "%RULE%"
netsh advfirewall firewall delete rule name="%RULE%" >nul 2>&1
netsh advfirewall firewall add rule name="%RULE%" dir=in action=allow protocol=TCP localport=%PORT% profile=private,domain description="LAN access for the email code monitor web page"
if errorlevel 1 (
  echo [ERROR] Failed to add the firewall rule.
  echo.
  pause
  exit /b 1
)

echo.
echo   [OK] Inbound rule added for TCP %PORT% (private + domain networks).
echo.
echo   Next:
echo     1. Run start_lan.bat
echo     2. On another device open  http://THIS-PC-IP:%PORT%/email_monitor.html
echo.
echo   To remove the rule later, run:
echo     netsh advfirewall firewall delete rule name="%RULE%"
echo.
pause
exit /b 0
