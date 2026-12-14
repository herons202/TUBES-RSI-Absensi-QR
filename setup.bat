@echo off
REM Instalasi sekali jalan: membuat virtualenv, memasang dependensi, dan menyiapkan .env
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python belum terpasang. Unduh Python 3.10+ dari https://www.python.org/downloads/
    echo         Centang "Add python.exe to PATH" saat instalasi.
    pause
    exit /b 1
)

if not exist venv (
    echo [1/3] Membuat virtual environment...
    python -m venv venv || (pause & exit /b 1)
)

echo [2/3] Memasang dependensi...
call venv\Scripts\python.exe -m pip install --upgrade pip >nul
call venv\Scripts\python.exe -m pip install -r requirements.txt || (pause & exit /b 1)

if not exist .env (
    echo [3/3] Membuat file .env dari .env.example ^(mode SQLite^)...
    copy .env.example .env >nul
) else (
    echo [3/3] File .env sudah ada, tidak diubah.
)

echo.
echo Selesai. Jalankan aplikasi dengan: run.bat
pause
