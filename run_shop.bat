@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start_here.bat first.
  pause
  exit /b 1
)
docker compose up -d --wait
if errorlevel 1 (
  echo Open Docker Desktop, wait until it is running, then try again.
  pause
  exit /b 1
)
echo The shop opens in your browser in a few seconds. Keep this window open. Press Ctrl+C here to stop it.
start "" /b cmd /c "timeout /t 5 /nobreak >nul & start http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m stylerank serve
pause
