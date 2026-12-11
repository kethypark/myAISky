@echo off
REM ===== myAISky : 기상청 인증키 교체 =====
REM   set_key.bat <새인증키>
REM .env 에 쓰기 전에 실제 기상청 API 로 키를 검증합니다.

setlocal
cd /d "%~dp0"

if "%~1"=="" (
    echo 사용법: set_key.bat ^<새인증키^>
    echo   예:   set_key.bat abc123def456...
    echo.
    echo data.go.kr 마이페이지의 "일반 인증키 (Decoding)" 값을 넣으세요.
    pause
    exit /b 2
)

if exist ".venv\Scripts\activate.bat" call ".venv\Scripts\activate.bat"

python scripts\set_kma_key.py %1

echo.
pause
endlocal
