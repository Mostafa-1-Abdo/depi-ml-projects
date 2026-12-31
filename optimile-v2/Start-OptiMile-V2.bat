@echo off
setlocal
cd /d "%~dp0"
if exist ".venv-v2\Scripts\python.exe" (
  ".venv-v2\Scripts\python.exe" scripts\start_v2.py %*
) else (
  where py >nul 2>nul
  if errorlevel 1 (
    python scripts\start_v2.py %*
  ) else (
    py -3.12 scripts\start_v2.py %*
  )
)
if errorlevel 1 pause
endlocal
