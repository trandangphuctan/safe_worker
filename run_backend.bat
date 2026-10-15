@echo off
chcp 65001 >nul
title Safe Worker - Backend (FastAPI)

cd /d "%~dp0"

echo ========================================================
echo         KHOI CHAY BACKEND - SAFE WORKER (FastAPI)
echo ========================================================
echo.

if not exist "venv\Scripts\activate.bat" (
    echo [LOI] Khong tim thay moi truong ao venv!
    echo Vui long tao moi truong ao va cai dat dependencies:
    echo   python -m venv venv
    echo   call venv\Scripts\activate.bat
    echo   pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo Dang kich hoat virtual environment...
call venv\Scripts\activate.bat

echo Dang kiem tra file cau hinh .env...
if not exist ".env" (
    if exist ".env.example" (
        echo [THONG BAO] File .env chua ton tai. Dang sao chep tu .env.example...
        copy ".env.example" ".env" >nul
    ) else (
        echo [CANH BAO] Khong tim thay file .env hoac .env.example!
    )
)

echo.
echo Dang khoi dong Backend tai: http://127.0.0.1:8000
echo   - API Health: http://127.0.0.1:8000/health
echo   - Swagger UI: http://127.0.0.1:8000/docs
echo.
echo Nhan Ctrl+C de dung server.
echo --------------------------------------------------------

python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

if %ERRORLEVEL% neq 0 (
    echo.
    echo [LOI] Backend da dung voi ma loi %ERRORLEVEL%.
)
echo.
pause
