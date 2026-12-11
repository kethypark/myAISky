@echo off
REM ===== myAISky : API server launcher (no auto-reload) =====
REM
REM   run_api.bat                   -> 0.0.0.0:8000
REM   run_api.bat 9000              -> 0.0.0.0:9000
REM   run_api.bat 9000 127.0.0.1    -> 127.0.0.1:9000 (this PC only)
REM
REM For development with auto-reload, use run.bat instead.

setlocal
cd /d "%~dp0"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8000"
set "HOST=%~2"
if "%HOST%"=="" set "HOST=0.0.0.0"

if exist ".venv\Scripts\activate.bat" (
    call ".venv\Scripts\activate.bat"
)

echo [myAISky API] App      : backend.main:app
echo [myAISky API] Bind     : %HOST%:%PORT%
echo [myAISky API] Docs     : http://127.0.0.1:%PORT%/docs
echo [myAISky API] Health   : http://127.0.0.1:%PORT%/health
echo [myAISky API] Reload   : off
echo.

python -m uvicorn backend.main:app --host %HOST% --port %PORT%

if errorlevel 1 (
    echo.
    echo [myAISky API] Server stopped with an error.
    echo [myAISky API] Install dependencies first: pip install -r requirements.txt
    pause
)
endlocal
