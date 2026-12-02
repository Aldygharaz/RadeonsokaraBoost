@echo off
setlocal
cd /d "%~dp0"

net session >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [*] Meminta hak Administrator untuk menjalankan Sokara Doctor...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 0
)

title SOKARA BOOST RADEON — SYSTEM DOCTOR ^& DIAGNOSTIC SUITE
color 0B

echo ===============================================================================
echo          SOKARA BOOST RADEON — ADVANCED SYSTEM DOCTOR ^& HEALTH CHECK
echo          Target: AMD Ryzen 7 3700X + Radeon RX 6700 XT + 16GB DDR4
echo ===============================================================================
echo [PENTING] Harap tutup aplikasi Sokara Boost Radeon terlebih dahulu
echo           sebelum menjalankan Auto-Repair atau Real-Time Self-Healing!
echo ===============================================================================
echo.

where python >nul 2>nul
if %ERRORLEVEL% NEQ 0 (
    color 0C
    echo [ERROR] Python tidak ditemukan di PATH sistem!
    echo Silakan install Python 3.11 atau tambahkan ke environment variable PATH.
    echo.
    pause
    exit /b 1
)

echo [*] Menjalankan audit sistem menyeluruh, integritas file, dan triage error...
echo.

python sokara_doctor.py --all

echo.
echo ===============================================================================
echo [PILIHAN TINDAKAN]
echo  1. Jalankan Auto-Repair (Perbaiki profiles/sessions corrupt, timer lock, dll)
echo  2. Salin Ringkasan AI Debug Prompt ke Clipboard (Siap paste ke AI)
echo  3. Jalankan Real-Time Self-Healing & Re-pin (Game & Audio Sanctuary)
echo  4. Buka Laporan Diagnostik Markdown Terakhir
echo  5. Selesai dan Keluar
echo ===============================================================================
set /p user_choice="Masukkan pilihan (1/2/3/4/5) [Default 5]: "

if "%user_choice%"=="1" (
    echo.
    echo [*] Menjalankan One-Click Self-Repair...
    python sokara_doctor.py --repair
    echo.
    pause
    exit /b 0
)

if "%user_choice%"=="2" (
    echo.
    echo [*] Menyalin AI Debug Prompt ke Clipboard...
    python sokara_doctor.py --clipboard
    echo.
    pause
    exit /b 0
)

if "%user_choice%"=="3" (
    echo.
    echo [*] Menjalankan Real-Time Self-Healing...
    python sokara_doctor.py --heal
    echo.
    pause
    exit /b 0
)

if "%user_choice%"=="4" (
    echo.
    echo [*] Membuka laporan Markdown terbaru...
    for /f "delims=" %%F in ('dir /b /o-d "logs\diagnostic_report_*.md" 2^>nul') do (
        start notepad "logs\%%F"
        goto :done
    )
    echo [!] Tidak ditemukan file laporan Markdown di folder logs.
    pause
)

:done
echo.
echo Selesai. Terima kasih telah menggunakan Sokara Doctor!
exit /b 0
