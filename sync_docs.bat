@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

rem ============================================================
rem  Regenerate docs\ from web\email_monitor.html
rem
rem  docs\ is the folder GitHub Pages serves. Never edit files in
rem  docs\ by hand - edit web\email_monitor.html and run this so
rem  the deployed copy always matches the source.
rem ============================================================

set "SRC=web\email_monitor.html"
set "DOCS=docs"

if not exist "%SRC%" (
  echo [ERROR] Source not found: %SRC%
  echo         Run this script from the email-code-monitor folder.
  exit /b 1
)

if not exist "%DOCS%" mkdir "%DOCS%" >nul 2>&1

echo.
echo   Source : %SRC%
echo   Target : %DOCS%\index.html  +  %DOCS%\email_monitor.html
echo.

copy /Y "%SRC%" "%DOCS%\index.html" >nul
if errorlevel 1 (
  echo [ERROR] Failed to write %DOCS%\index.html
  exit /b 1
)

copy /Y "%SRC%" "%DOCS%\email_monitor.html" >nul
if errorlevel 1 (
  echo [ERROR] Failed to write %DOCS%\email_monitor.html
  exit /b 1
)

rem ---- Verify the copies are byte-identical to the source ----
fc /b "%SRC%" "%DOCS%\index.html" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] %DOCS%\index.html does not match the source.
  exit /b 1
)
fc /b "%SRC%" "%DOCS%\email_monitor.html" >nul 2>&1
if errorlevel 1 (
  echo [ERROR] %DOCS%\email_monitor.html does not match the source.
  exit /b 1
)

for %%F in ("%SRC%") do set "SIZE=%%~zF"
echo   [OK] docs\ updated and verified ^(%SIZE% bytes^).
echo.

rem Only pause when double-clicked, not when called from another script
if /I "%~1"=="/nopause" exit /b 0
if /I "%~1"=="silent" exit /b 0
pause
exit /b 0
