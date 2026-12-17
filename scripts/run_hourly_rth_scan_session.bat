@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_EXE=%~dp0..\.venv3135\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

set "IBKR_MODE=%~1"
if /I not "%IBKR_MODE%"=="--live" if /I not "%IBKR_MODE%"=="--paper" (
    echo Pass --live or --paper as the first argument.
    exit /b 2
)
set "TICKER=%~2"
set "EXPIRATION=%~3"
if not exist output\hourly_rth_sessions mkdir output\hourly_rth_sessions

if defined TICKER if defined EXPIRATION goto CUSTOM_TICKER_EXPIRY
if defined TICKER goto CUSTOM_TICKER
if defined EXPIRATION goto CUSTOM_EXPIRY
goto DEFAULT_SCAN

:DEFAULT_SCAN
"%PYTHON_EXE%" scripts\run_hourly_rth_scan_session.py %IBKR_MODE% --tickers MSFT META QQQ --interval-minutes 60 --wait-for-open
exit /b %ERRORLEVEL%

:CUSTOM_TICKER
"%PYTHON_EXE%" scripts\run_hourly_rth_scan_session.py %IBKR_MODE% --tickers "%TICKER%" --interval-minutes 60 --wait-for-open
exit /b %ERRORLEVEL%

:CUSTOM_EXPIRY
"%PYTHON_EXE%" scripts\run_hourly_rth_scan_session.py %IBKR_MODE% --tickers MSFT META QQQ --expiration "%EXPIRATION%" --interval-minutes 60 --wait-for-open
exit /b %ERRORLEVEL%

:CUSTOM_TICKER_EXPIRY
"%PYTHON_EXE%" scripts\run_hourly_rth_scan_session.py %IBKR_MODE% --tickers "%TICKER%" --expiration "%EXPIRATION%" --interval-minutes 60 --wait-for-open
exit /b %ERRORLEVEL%
