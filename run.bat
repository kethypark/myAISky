@echo off
REM ===== myAISky : FastAPI backend launcher =====
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
)

echo [myAISky] Starting FastAPI backend...
echo [myAISky] Dashboard : http://127.0.0.1:8000
echo [myAISky] API docs  : http://127.0.0.1:8000/docs
echo.

python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

if errorlevel 1 (
    echo.
    echo [myAISky] Server stopped with an error.
    echo [myAISky] Install dependencies first: pip install -r requirements.txt
    pause
)
