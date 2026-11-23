@echo off
rem PlanCo showroom: a separate, clean copy of the app for clients, friends and testers (your own plans are not in it).
rem It runs on this laptop at port 8100, on the Wi-Fi network, and (with cloudflared installed) on a free internet link.
rem It never uses your AI keys (backend\.env): the assistant runs offline and lifelike pictures are off.
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" ( echo Run start.bat once first: it installs PlanCo. & pause & exit /b )
if not exist "..\frontend\dist\index.html" ( echo Run start.bat once first: it builds the app screens. & pause & exit /b )
set "KBP_DATA_DIR=%~dp0testing\showroom"
set "KBP_SEED_DEMO=0"
set "KBP_NO_ENV_FILE=1"
set "KBP_AI_PROVIDER=offline"
echo.
echo  PlanCo showroom
echo  - On this laptop:   http://127.0.0.1:8100
echo  - On a phone on the same Wi-Fi: http://THIS-LAPTOP-IP:8100   (find the IP with: ipconfig, "IPv4 Address")
where cloudflared >nul 2>nul
if errorlevel 1 (
  echo  - For people elsewhere: install the free link tool once with   winget install Cloudflare.cloudflared
  echo    then run this file again.
) else (
  echo  - For people elsewhere: a second window opens and shows a link like https://....trycloudflare.com
  echo    Send them that link. It works while both windows stay open, and changes each time you start.
  start "PlanCo internet link - keep open" cmd /k cloudflared tunnel --url http://127.0.0.1:8100
)
echo  Close this window to stop the showroom.
echo.
start "" cmd /c "timeout /t 6 >nul & start http://127.0.0.1:8100"
".venv\Scripts\python.exe" -m uvicorn app.main:build --factory --host 0.0.0.0 --port 8100
