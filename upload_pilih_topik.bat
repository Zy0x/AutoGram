@echo off
setlocal
title AutoGram Smart Media Uploader - Pilih Topik Target
chcp 65001 >nul

set "SCRIPT_DIR=%~dp0"
set "PYTHON_SCRIPT=%SCRIPT_DIR%tools\upload_donghua\upload_donghua.py"
set "PYTHON_BIN=F:\Dev\toolchains\py-autogram\Scripts\python.exe"

if not exist "%PYTHON_BIN%" (
    set "PYTHON_BIN=python"
    python --version >nul 2>&1
    if errorlevel 1 (
        echo [ERROR] Python tidak terdeteksi di PATH sistem.
        echo Silakan install Python 3.8+ atau tambahkan ke environment PATH.
        pause
        exit /b 1
    )
)

:: Jalankan uploader dalam mode interaktif pemilihan topik
"%PYTHON_BIN%" -u "%PYTHON_SCRIPT%" --select-topic %*

if %errorlevel% neq 0 (
    echo.
    echo [SELESAI DENGAN CATATAN/ERROR] Tekan tombol apa saja untuk menutup...
    pause >nul
)

endlocal
