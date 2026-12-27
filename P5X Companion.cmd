@echo off
setlocal
cd /d "%~dp0"
py -3.14 -I -S -B "%~dp0companion.py" %*
if errorlevel 1 (
  echo P5X Companion stopped. This build uses 64-bit Python 3.14 for Windows.
  if "%~1"=="" pause
  exit /b 1
)
endlocal
