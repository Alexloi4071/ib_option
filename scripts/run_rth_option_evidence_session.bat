@echo off
setlocal
cd /d D:\option_trading_system
set "IBKR_MODE=%~1"
if /I not "%IBKR_MODE%"=="--live" if /I not "%IBKR_MODE%"=="--paper" (
    echo no IBKR mode stated - pass --live or --paper as the first argument
    exit /b 2
)
if not exist output\rth_evidence_sessions mkdir output\rth_evidence_sessions
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "RUN_STAMP=%%i"
.venv3135\Scripts\python.exe scripts\run_rth_option_evidence_session.py %IBKR_MODE% --tickers AAPL MSFT SKYH --expiration 2026-11-20 2026-12-18 --limit 40 --output-dir output\rth_evidence_sessions --ranking-output-dir output\cross_ticker_rankings --collection-output-dir output\paper_rth > "output\rth_evidence_sessions\console_%RUN_STAMP%.log" 2>&1
exit /b %ERRORLEVEL%
