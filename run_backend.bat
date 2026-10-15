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

echo Dang kiem tra dich vu MySQL...
netstat -ano | findstr :3306 >nul
if %ERRORLEVEL% neq 0 (
    if exist "C:\xampp\mysql_start.bat" (
        echo [THONG BAO] MySQL chua chay. Dang tu dong bat MySQL tu XAMPP...
        start "" /min "C:\xampp\mysql_start.bat"
        timeout /t 3 /nobreak >nul
    ) else (
        echo [CANH BAO] Khong tim thay MySQL tren port 3306!
        echo Hay mo XAMPP/Laragon va bam Start MySQL truoc khi dang nhap admin.
    )
) else (
    echo [OK] MySQL dang hoat dong tren port 3306.
)

echo.
echo Dang khoi dong Backend tai: http://127.0.0.1:8000
echo   - API Health: http://127.0.0.1:8000/health
echo   - Swagger UI: http://127.0.0.1:8000/docs
echo.
echo Nhan Ctrl+C de dung server.
echo --------------------------------------------------------

netstat -ano | findstr :8000 | findstr LISTENING >nul
if %ERRORLEVEL% equ 0 (
    echo [THONG BAO] Port 8000 dang bi chiem dung. Dang giai phong port 8000...
    for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8000 ^| findstr LISTENING') do taskkill /f /pid %%a >nul 2>&1
    timeout /t 1 /nobreak >nul
)

python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

if %ERRORLEVEL% neq 0 (
    echo.
    echo [LOI] Backend da dung voi ma loi %ERRORLEVEL%.
)
echo.
pause
