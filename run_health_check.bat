@echo off
setlocal
cd /d "%~dp0"
echo ======================================================================
echo SOKARA BOOST RADEON — PRE-SESSION SYSTEM INTEGRITY HEALTH CHECK
echo ======================================================================
python tests\run_all_tests.py
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] Health check detected failures! Review logs above.
    pause
    exit /b 1
) else (
    echo.
    echo [SUCCESS] All system harmony and anti-conflict layers are nominal.
    pause
    exit /b 0
)
