@echo off
if not "%OPTION_WEB_ENABLE%"=="1" (
    echo Web UI is disabled by default. Set OPTION_WEB_ENABLE=1 to launch explicitly.
    exit /b 2
)
echo Starting Option Scanner Pro Web UI...
cd /d "%~dp0"
echo Installing Dependencies...
pip install fastapi uvicorn jinja2 aiofiles
echo Launching Server...
python -m uvicorn web_ui.web_app:app --host 127.0.0.1 --port 8000 --log-level info
pause
