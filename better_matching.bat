@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start_here.bat first.
  pause
  exit /b 1
)
echo This downloads a trained fashion model, so that "gown for a wedding" also finds evening dresses.
echo It needs a few GB of disk space and may run for an hour or more. You can close it and start it again later.
echo.
docker compose up -d --wait
if errorlevel 1 (
  echo Open Docker Desktop, wait until it is running, then try again.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-models.txt || goto failed
".venv\Scripts\python.exe" -m stylerank embed || goto failed
echo.
echo DONE. Restart the shop to use it.
pause
exit /b 0
:failed
echo.
echo It stopped before the end. Start this file again to go on, or send the lines above to Claude.
pause
exit /b 1
