@echo off
REM Menjalankan aplikasi. Jalankan setup.bat terlebih dahulu jika belum.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
    echo Virtual environment belum ada. Menjalankan setup.bat terlebih dahulu...
    call setup.bat
)
start "" http://127.0.0.1:5000
venv\Scripts\python.exe run.py
pause
