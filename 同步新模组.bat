@echo off
chcp 65001 >nul
setlocal
title Probably Stolen - 模组启用列表同步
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
  echo.
  echo   [!] 没找到 Python 3。需要 3.8 或更新版本。
  echo       https://www.python.org/downloads/windows/
  echo       安装时记得勾 "Add python.exe to PATH"。
  echo.
  pause
  exit /b 1
)

%PY% "%~dp0mods_sync.py" %*
echo.
pause >nul
endlocal
