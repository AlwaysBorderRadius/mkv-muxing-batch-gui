@echo off
rem Run GUI without compiling. Double-click friendly.
rem Uses .venv first, falls back to system python.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)
"%PY%" main.py
if errorlevel 1 (
  echo.
  echo [Run-GUI] exit code %errorlevel%. See traceback above.
  pause
)
endlocal
