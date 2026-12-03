@echo off
cd /d D:\option_trading_system
set "IBKR_MODE=%~1"
if /I not "%IBKR_MODE%"=="--live" if /I not "%IBKR_MODE%"=="--paper" (
    echo no IBKR mode stated - pass --live or --paper as the first argument
    exit /b 2
)
if not exist output\long_call_scans mkdir output\long_call_scans
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "RUN_STAMP=%%i"
python scripts\run_long_call_scan.py --tickers MU VZ NFLX MSFT %IBKR_MODE% --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
