@echo off
setlocal enabledelayedexpansion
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
  echo   Right-click allow_firewall.bat  -^>  "Run as administrator"
  echo.
  pause
  exit /b 1
)

rem ---- Show this machine's LAN IP(s) ----
echo   This machine's LAN address(es):
echo.
for /f "tokens=2 delims=:" %%A in ('ipconfig ^| findstr /C:"IPv4"') do (
  set "IP=%%A"
  set "IP=!IP: =!"
  if not "!IP!"=="" echo       http://!IP!:%PORT%/email_monitor.html
)
echo.

rem ---- Show firewall state so problems are visible ----
echo   Firewall state per profile:
netsh advfirewall show allprofiles state 2>nul | findstr /C:"Profile" /C:"State" /C:"ON" /C:"OFF"
echo.
echo   Active network profile(s):
powershell -NoProfile -Command "Get-NetConnectionProfile | ForEach-Object { '      ' + $_.Name + '  ->  ' + $_.NetworkCategory }" 2>nul
echo.

rem ---- Add inbound rule for ALL profiles ----
rem Note: this machine's network may be classified as Public (very common on
rem Windows for a normal home/office LAN). A private-only rule would silently
rem fail there, so we open the port on every profile. The rule only opens this
rem one TCP port, and the server only listens while start_lan.bat is running.
echo   Adding inbound rule: "%RULE%"
netsh advfirewall firewall delete rule name="%RULE%" >nul 2>&1
netsh advfirewall firewall add rule name="%RULE%" dir=in action=allow protocol=TCP localport=%PORT% profile=any description="LAN access for the email code monitor web page"
if errorlevel 1 (
  echo.
  echo [ERROR] Failed to add the firewall rule.
  echo.
  pause
  exit /b 1
)

echo.
echo   [OK] Inbound rule added for TCP %PORT% on ALL network profiles.
echo.
echo   ------------------------------------------------------------
echo   SECURITY NOTE
echo   The port is open on every network profile, including Public.
echo   The server only listens while start_lan.bat is running, so
echo   close that window when you are done. Do not leave it running
echo   on untrusted Wi-Fi (cafe / hotel / airport).
echo   ------------------------------------------------------------
echo.
echo   Next steps:
echo     1. Run start_lan.bat  (keep its window open)
echo     2. On another device open  http://THIS-PC-IP:%PORT%/email_monitor.html
echo.
echo   To remove the rule later:
echo     netsh advfirewall firewall delete rule name="%RULE%"
echo.
pause
exit /b 0
