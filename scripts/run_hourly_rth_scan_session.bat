@echo off
cd /d D:\option_trading_system
set "IBKR_MODE=%~1"
if /I not "%IBKR_MODE%"=="--live" if /I not "%IBKR_MODE%"=="--paper" (
    echo no IBKR mode stated - pass --live or --paper as the first argument
    exit /b 2
)
if not exist output\hourly_rth_sessions mkdir output\hourly_rth_sessions
python scripts\run_hourly_rth_scan_session.py %IBKR_MODE% --tickers MSFT META QQQ --interval-minutes 60 --wait-for-open
