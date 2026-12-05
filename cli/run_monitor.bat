@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "TARGET=%~1"

if not "%~1"=="" goto havefile

echo Email verification code monitor
echo.
set "TARGET="
set /p "TARGET=Drag a txt file here or paste its path: "
if not defined TARGET goto noarg

:havefile
set "TARGET=!TARGET:"=!"
for /f "tokens=* delims= " %%A in ("!TARGET!") do set "TARGET=%%A"

if not exist "!TARGET!" goto notfound
if exist "!TARGET!\" goto isdir

echo.
echo   Choose mode:
echo     1. Sequential - one email at a time, auto next on code, Enter/s skip [default]
echo     2. Concurrent - poll all emails at the same time
echo.
set "MODE="
set /p "MODE=Enter 1 or 2 [1]: "
if "!MODE!"=="2" goto con

:seq
echo.
echo Starting SEQUENTIAL monitor (interval 5s)
echo   - press Enter or s to skip current email
echo   - press q to quit
echo.
python "%~dp0email_code_monitor.py" "!TARGET!" -s -i 5
if errorlevel 9009 goto nopython
goto end

:con
echo.
echo Starting CONCURRENT monitor (interval 5s, workers 8)...
echo.
python "%~dp0email_code_monitor.py" "!TARGET!" -i 5 -w 8
if errorlevel 9009 goto nopython
goto end

:noarg
echo [ERROR] No file path given.
goto end

:notfound
echo [ERROR] File not found: !TARGET!
echo Hint: keep the double quotes if the path contains spaces.
goto end

:isdir
echo [ERROR] That is a directory, not a file: !TARGET!
goto end

:nopython
echo.
echo [ERROR] python was not found. Install Python and add it to PATH.
goto end

:end
echo.
pause
