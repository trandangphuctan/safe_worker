@echo off
chcp 65001 >nul
title Safe Worker - Frontend (Streamlit)

cd /d "%~dp0"

echo ========================================================
echo        KHOI CHAY FRONTEND - SAFE WORKER (Streamlit)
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

echo.
echo Dang khoi dong Frontend Streamlit tai: http://localhost:8501
echo Nhan Ctrl+C de dung Streamlit.
echo --------------------------------------------------------

python -m streamlit run frontend/Home.py

if %ERRORLEVEL% neq 0 (
    echo.
    echo [LOI] Frontend da dung voi ma loi %ERRORLEVEL%.
)
echo.
pause
