@echo off
setlocal
cd /d "%~dp0"
title Sokara Radeon Boost Launcher

:: Check for Administrator privileges
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo Permintaan hak Administrator terdeteksi. Membuka dengan elevasi Admin...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b 0
)

:: Locate RadeonBoost.exe
set "TARGET_EXE=%~dp0RadeonBoost.exe"
if not exist "%TARGET_EXE%" (
    set "TARGET_EXE=%~dp0dist\RadeonBoost.exe"
)

if not exist "%TARGET_EXE%" (
    echo [ERROR] RadeonBoost.exe tidak ditemukan di direktori saat ini maupun di subfolder dist.
    pause
    exit /b 1
)

echo Menjalankan Sokara Radeon Boost dengan hak Administrator...
start "" "%TARGET_EXE%"
exit /b 0

