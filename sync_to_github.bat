@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo.
echo ============================================================
echo   Sync to GitHub : https://github.com/xinjugg/email
echo ============================================================
echo.

rem --- Force openssl TLS backend (this machine's schannel has cert issues) ---
git config http.sslBackend openssl >nul 2>&1

rem --- Regenerate docs\ from web\email_monitor.html so GitHub Pages
rem     always serves the same version as the local web app ---
echo [0/3] Refreshing docs\ for GitHub Pages...
if exist "sync_docs.bat" (
  call "%~dp0sync_docs.bat" /nopause
  if errorlevel 1 (
    echo [ERROR] Failed to refresh docs\. Fix it before syncing.
    echo.
    pause
    exit /b 1
  )
) else (
  echo [WARN] sync_docs.bat not found, docs\ will not be refreshed.
)
echo.

rem --- Safety: never allow secrets to be tracked ---
git ls-files | findstr /I /C:"bot_config.json" /C:"bot_results" >nul 2>&1
if not errorlevel 1 (
  echo [SECURITY] bot_config.json or bot_results is tracked by git!
  echo Fix it before syncing:
  echo     git rm --cached telegram/bot_config.json
  echo     git rm -r --cached telegram/bot_results
  echo.
  pause
  exit /b 1
)

rem --- Check whether there is anything to do ---
set "HASCHANGE=0"
for /f "delims=" %%L in ('git status --porcelain') do set "HASCHANGE=1"

if "!HASCHANGE!"=="0" (
  rem --- Nothing staged: still need to push if local is ahead or upstream missing ---
  set "NEEDPUSH=0"

  rem No upstream configured yet -> must push
  git rev-parse --abbrev-ref --symbolic-full-name @{u} >nul 2>&1
  if errorlevel 1 set "NEEDPUSH=1"

  rem Local ahead of remote -> must push
  if "!NEEDPUSH!"=="0" (
    git status -sb | findstr /C:"ahead" >nul 2>&1
    if not errorlevel 1 set "NEEDPUSH=1"
  )

  if "!NEEDPUSH!"=="0" (
    echo [OK] Nothing to do, already up to date.
    echo.
    pause
    exit /b 0
  )
  echo [INFO] No new file changes, but local commits still need pushing.
  goto push
)

echo [1/3] Staging changes...
git add -A
if errorlevel 1 goto fail

echo [2/3] Creating commit...
rem %* keeps the quotes the user typed, so strip them before building -m
set "MSG=%*"
if not defined MSG set "MSG=chore: sync %DATE% %TIME%"
set "MSG=%MSG:"=%"
git commit -m "%MSG%"
if errorlevel 1 (
  echo [WARN] Nothing committed, continuing to push anyway.
)

:push
echo [3/3] Pushing to origin/main...
git push -u origin main
if errorlevel 1 goto fail

echo.
echo [OK] Synced successfully.
git log --oneline -3
echo.
pause
exit /b 0

:fail
echo.
echo [ERROR] Sync failed. See messages above.
echo.
echo   If it says "could not read Username" or asks for credentials:
echo     - Windows: a Git Credential Manager window should pop up.
echo       Username = your GitHub name, password = a Personal Access Token.
echo     - If no window appears, run this once to store the token:
echo         git config --global credential.helper manager
echo         git push -u origin main
echo.
echo   If it says "unable to access ... schannel":
echo     this script already forces the openssl backend; run again.
echo.
echo   Make sure https://github.com/xinjugg/email exists.
echo.
pause
exit /b 1
