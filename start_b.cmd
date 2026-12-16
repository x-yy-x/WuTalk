@echo off
cd /d "%~dp0"
"..\.venv-b\Scripts\python.exe" -m work.start_b
if errorlevel 1 pause
