@echo off
setlocal
cd /d "%~dp0"
python -c "import customtkinter" >nul 2>&1
if errorlevel 1 (
    echo CustomTkinter is missing. Installing...
    python -m pip install --user -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo CustomTkinter installation failed.
        pause
        exit /b 1
    )
)
python "%~dp0config-editor.py" %*
if errorlevel 1 pause
