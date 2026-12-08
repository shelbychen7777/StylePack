@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m stylepack.gui.app --project "%ROOT%"
) else (
    echo [StylePack] Virtual environment not found. Run: pip install -e ".[gui]"
    pause
)
