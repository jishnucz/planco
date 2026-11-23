@echo off
rem PlanCo: double-click to start. First run installs everything (needs Python 3.11+ and Node.js 18+).
cd /d "%~dp0backend"
netstat -ano | findstr /r /c:"127.0.0.1:8000 .*LISTENING" >nul
if not errorlevel 1 (
  echo PlanCo is already running. Opening it in the browser.
  start "" http://127.0.0.1:8000
  exit /b
)
if not exist ".venv\Scripts\python.exe" (
  echo First start: setting up Python packages. This takes a few minutes.
  python -m venv .venv || goto :nopython
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :failed
)
if not exist "..\frontend\dist\index.html" (
  echo First start: building the app screens. This takes a few minutes.
  pushd ..\frontend
  call npm install || goto :failed
  call npm run build || goto :failed
  popd
)
rem the plans made so far (father_cp, rough_draw28, ...) are in testing\rundata: keep using them when that folder is there
if exist "..\testing\rundata\app.db" set "KBP_DATA_DIR=%~dp0testing\rundata"
echo Starting PlanCo at http://127.0.0.1:8000  (close this window to stop it)
start "" cmd /c "timeout /t 5 >nul & start http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn app.main:build --factory --port 8000
exit /b

:nopython
echo Python was not found. Install Python 3.11 or newer from https://www.python.org and tick "Add python.exe to PATH".
pause
exit /b 1
:failed
echo Setup failed: see the messages above.
pause
exit /b 1
