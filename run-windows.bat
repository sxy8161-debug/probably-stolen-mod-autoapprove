@echo off
chcp 65001 >nul
setlocal
title Probably Stolen - Mod Auto Approve
set "PYTHONIOENCODING=utf-8"
cd /d "%~dp0"

set "PY="
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if %errorlevel%==0 set "PY=python"
)
if not defined PY (
  where python3 >nul 2>nul
  if %errorlevel%==0 set "PY=python3"
)

if not defined PY (
  echo.
  echo   [!] Python 3 not found. This tool needs Python 3.8 or newer.
  echo       Download: https://www.python.org/downloads/windows/
  echo       Remember to tick "Add python.exe to PATH" while installing.
  echo.
  pause
  exit /b 1
)

%PY% "%~dp0patch_mods.py" %*
echo.
pause >nul
endlocal
