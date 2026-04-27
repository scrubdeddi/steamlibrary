@echo off
echo ==========================================
echo   steamlibrary - Steam Library Analyzer
echo ==========================================
echo.

REM Check if Python is installed
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo ERROR: Python ist nicht installiert!
    echo Bitte installiere Python von https://www.python.org/downloads/
    pause
    exit /b 1
)

REM Install dependencies if needed
echo Pruefe Dependencies...
python -m pip install -r requirements.txt --quiet

echo.
echo ==========================================
echo   Server startet auf http://localhost:5000
echo ==========================================
echo.
echo Druecke STRG+C zum Beenden
echo.

REM Start the server
python server.py

pause
