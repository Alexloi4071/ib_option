@echo off
cd /d D:\option_trading_system
if not exist output\long_call_scans mkdir output\long_call_scans
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "RUN_STAMP=%%i"
python scripts\run_long_call_scan.py --tickers MU VZ NFLX MSFT --paper --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
