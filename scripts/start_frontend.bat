@echo off
echo ============================================
echo  Driver Monitoring System - Frontend Server
echo ============================================
echo.

cd /d "%~dp0..\frontend"

if not exist "node_modules" (
    echo Installing dependencies...
    npm install
    echo Dependencies installed.
    echo.
)

echo Starting React development server...
echo Press Ctrl+C to stop.
echo.
npm run dev

pause
