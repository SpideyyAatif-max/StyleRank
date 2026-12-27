@echo off
cd /d "%~dp0"
echo This builds the public site and runs it on this computer, with the invented shop.
echo The first time takes several minutes. Open http://127.0.0.1:8010 when it says "Uvicorn running".
echo Press Ctrl+C here to stop it.
echo.
docker compose -f docker-compose.public.yml up --build
pause
