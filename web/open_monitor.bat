@echo off
setlocal
cd /d "%~dp0"

set "MODE=%~1"
if /i "%MODE%"=="serve" goto serve

echo.
echo   Email verification code monitor - Web UI
echo.
echo     1. Open the HTML file directly (default)
echo     2. Start a local web server, then open in browser
echo.
set "MODE="
set /p "MODE=Enter 1 or 2 [1]: "
if "%MODE%"=="2" goto serve

start "" "%~dp0email_monitor.html"
goto end

:serve
echo.
echo Starting local server on http://127.0.0.1:8899/email_monitor.html
echo Press Ctrl+C in this window to stop the server.
echo.
start "" "http://127.0.0.1:8899/email_monitor.html"
python -m http.server 8899 --bind 127.0.0.1 --directory "%~dp0"
if errorlevel 9009 echo [ERROR] python was not found. Just open email_monitor.html directly.

:end
endlocal
