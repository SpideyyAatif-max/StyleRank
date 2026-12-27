@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start_here.bat first.
  pause
  exit /b 1
)
echo This lets the assistant use Google's Gemini to understand requests.
echo Google receives only what shoppers type, never product or customer data.
echo Get a key at https://aistudio.google.com/apikey
echo.
".venv\Scripts\python.exe" -m stylerank add-key
pause
