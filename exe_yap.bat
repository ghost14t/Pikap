@echo off
chcp 65001 >nul
title Pikap - EXE Olusturucu

echo ========================================================
echo           PIKAP - TEK DOSYA (.EXE) DERLEME
echo ========================================================
echo.

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [HATA] Sisteminizde Python bulunamadi!
    echo Lutfen Python kurun ve PATH'e ekleyin.
    pause
    exit /b 1
)

echo 1. Gerekli paketler yukleniyor (PyInstaller, PySide6, mutagen)...
python -m pip install --upgrade pyinstaller PySide6 mutagen

echo.
echo 2. EXE derleniyor (Lutfen bekleyin, 1-2 dakika surebilir)...
python -m PyInstaller --noconsole --onefile --clean --name "Pikap" --add-data "styles.qss;." main.py

if %errorlevel% neq 0 (
    echo.
    echo [HATA] EXE derleme sirasinda bir sorun olustu.
    pause
    exit /b 1
)

echo.
echo ========================================================
echo   BASARILI! Pikap.exe "dist" klasorunde olusturuldu.
echo ========================================================
echo.
explorer dist
pause
