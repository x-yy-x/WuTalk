@echo off
setlocal
cd /d "%~dp0"

rem WuTalk app launcher (Member C, port 8000). ASCII-only for cmd.exe safety.
rem Usage: start_app.cmd [mock^|live]    default: mock (demo, no model files needed)

set "MODE=%~1"
if "%MODE%"=="" set "MODE=mock"
if /i "%MODE%"=="demo" set "MODE=mock"
if /i "%MODE%"=="mock" goto mode_ok
if /i "%MODE%"=="live" goto mode_ok
echo Usage: start_app.cmd [mock^|live]
exit /b 2

:mode_ok
if exist ".venv\Scripts\python.exe" goto deps
echo [1/3] Creating Python 3.13 virtual environment .venv ...
py -3.13 -m venv .venv
if not errorlevel 1 goto deps
echo Failed to create .venv. Please install Python 3.13: py -3.13 --version
pause
exit /b 1

:deps
echo [2/3] Checking app dependencies ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r app\backend\requirements-app.txt
if not errorlevel 1 goto run
echo Failed to install dependencies. Check network or pip index.
pause
exit /b 1

:run
if /i "%MODE%"=="live" echo [live] Make sure ASR 8001, TTS 8002 and Understanding 8003 are running.
if /i "%MODE%"=="mock" echo [mock] Demo mode: fixed ASR samples, pre-generated TTS audio, local rules.
echo [3/3] Starting WuTalk: http://127.0.0.1:8000   (API docs: http://127.0.0.1:8000/docs)
echo       Press Ctrl+C to stop.
set "WUTALK_APP_MODE=%MODE%"
".venv\Scripts\python.exe" -m uvicorn app.backend.main:app --host 127.0.0.1 --port 8000
if errorlevel 1 pause
endlocal
