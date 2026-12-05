@echo off
setlocal
cd /d "%~dp0"

if not exist "bot_config.json" (
  echo [INFO] bot_config.json not found, creating template...
  python telegram_bot.py >nul 2>&1
)

findstr /C:"\"token\": \"\"" bot_config.json >nul 2>&1
if not errorlevel 1 (
  echo.
  echo ================================================================
  echo   Token not configured yet
  echo ================================================================
  echo.
  echo   1. Open Telegram and search @BotFather
  echo   2. Send /newbot and follow the prompts
  echo   3. Copy the token it gives you
  echo   4. Paste it into bot_config.json  ^("token" field^)
  echo.
  echo   File: %~dp0bot_config.json
  echo.
  notepad "%~dp0bot_config.json"
  echo   After saving, run this file again.
  echo.
  pause
  exit /b 1
)

echo Starting Telegram bot... Press Ctrl+C to stop.
echo.
python telegram_bot.py
if errorlevel 9009 (
  echo.
  echo [ERROR] python not found. Install Python and add it to PATH.
)

echo.
pause
