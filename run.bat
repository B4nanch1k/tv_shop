@echo off
chcp 65001 >nul
cd /d D:\kod\internettehnol\tvshop

set "PY=C:\Users\user\AppData\Local\Programs\Python\Python315\python.exe"
if not exist "%PY%" set "PY=py"

if "%1"=="test" (
  "%PY%" -W ignore::DeprecationWarning -m pytest -q
  pause
  exit /b %errorlevel%
)

echo Starting server at http://127.0.0.1:8000 ...
"%PY%" -m uvicorn backend.main:app --reload --port 8000