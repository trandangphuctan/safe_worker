@echo off
chcp 65001 >nul
title Safe Worker - Khoi dong he thong

cd /d "%~dp0"

echo ========================================================
echo          KHOI DONG TOAN BO HE THONG SAFE WORKER
echo ========================================================
echo.

if not exist "venv\Scripts\activate.bat" (
    echo [LOI] Khong tim thay moi truong ao venv!
    echo Vui long tao moi truong ao va cai dat dependencies truoc khi chay.
    echo.
    pause
    exit /b 1
)

echo [1/2] Dang khoi chay Backend trong cua so moi...
start "Safe Worker - Backend (FastAPI)" "%~dp0run_backend.bat"

echo Cho 4 giay de MySQL va Backend khoi dong...
timeout /t 4 /nobreak >nul

echo [2/2] Dang khoi chay Frontend trong cua so moi...
start "Safe Worker - Frontend (Streamlit)" "%~dp0run_frontend.bat"

echo.
echo ========================================================
echo Da mo ca Backend va Frontend o 2 cua so rieng biet!
echo Ban co the dong cua so nay ma khong anh huong den ung dung.
echo ========================================================
timeout /t 5
