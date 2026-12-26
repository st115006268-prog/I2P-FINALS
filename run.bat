@echo off
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo First start: setting up Python packages. This can take a few minutes...
    py -3 -m venv venv 2>nul || python -m venv venv
)
if not exist "venv\Scripts\python.exe" (
    echo Python was not found. Install Python 3.10 or newer from https://www.python.org/downloads/
    pause
    exit /b 1
)
if not exist "venv\.installed" (
    "venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installing the packages failed. See the message above.
        pause
        exit /b 1
    )
    echo ok> "venv\.installed"
)

"venv\Scripts\python.exe" ARCADIA.py %*
if errorlevel 1 pause
