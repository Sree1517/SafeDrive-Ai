@echo off
echo ============================================
echo  Driver Monitoring System - Backend Server
echo ============================================
echo.

cd /d "%~dp0..\backend"

if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
    echo Virtual environment created.
    echo.
)

call venv\Scripts\activate.bat

echo Installing / updating dependencies...
pip install -r requirements.txt
echo.

echo Starting FastAPI server on http://0.0.0.0:8000 ...
echo Press Ctrl+C to stop.
echo.
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

pause
