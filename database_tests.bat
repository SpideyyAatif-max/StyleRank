@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start_here.bat first.
  pause
  exit /b 1
)
echo This times the database and lets 200 made-up shoppers buy at once, in a separate scratch database.
echo Your shop data is not changed. Close the shop first, and do not click inside this window while it runs.
".venv\Scripts\python.exe" first_run.py --experiments
echo.
pause
