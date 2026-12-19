@echo off
chcp 65001 >nul
echo ============================================
echo   HTD AI MARKETING OFFICE V1.0 - STOPPING
echo ============================================
taskkill /FI "WINDOWTITLE eq HTD-Backend*" /T /F >nul 2>&1
taskkill /FI "WINDOWTITLE eq HTD-Frontend*" /T /F >nul 2>&1
echo Da dung Backend va Frontend HTD AI Marketing Office.
pause
