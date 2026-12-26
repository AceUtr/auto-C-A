@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
title WorkBuddy Screenshot Receiver

where python >nul 2>nul
if %errorlevel%==0 (
  python receiver\receiver.py
) else (
  where py >nul 2>nul
  if %errorlevel%==0 (
    py -3 receiver\receiver.py
  ) else (
    echo Python 3 was not found. Please install Python 3 and try again.
  )
)

echo.
echo Receiver stopped. Press any key to close.
pause >nul
