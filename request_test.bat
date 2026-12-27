@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start_here.bat first.
  pause
  exit /b 1
)
echo This does the next step of the 80-request test. Run it again after everybody has finished rating.
echo.
".venv\Scripts\python.exe" -m stylerank request-test
echo.
pause
