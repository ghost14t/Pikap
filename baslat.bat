@echo off
chcp 65001 >nul
title Pikap - Baslatiliyor...

echo ========================================================
echo               PIKAP MUZIK CALAR
echo ========================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [HATA] Sisteminizde Python bulunamadi!
    echo Lutfen https://www.python.org adresinden Python 3.11 veya uzerini kurun.
    echo (Kurulum ekraninda "Add python.exe to PATH" kutucugunu isaretlemeyi unutmayin.)
    echo.
    pause
    exit /b 1
)

echo Paketler kontrol ediliyor (PySide6, mutagen)...
python -m pip install -r requirements.txt --quiet

echo.
echo Pikap baslatiliyor...
start "" pythonw main.py
exit
