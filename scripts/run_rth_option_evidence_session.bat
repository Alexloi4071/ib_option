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
if /I "%IBKR_MODE%"=="--live" (
    set "COLLECTION_DIR=output\live_rth"
) else (
    set "COLLECTION_DIR=output\paper_rth"
)
if not exist output\rth_evidence_sessions mkdir output\rth_evidence_sessions
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "RUN_STAMP=%%i"

if defined TICKER if defined EXPIRATION goto CUSTOM_TICKER_EXPIRY
if defined TICKER goto CUSTOM_TICKER
if defined EXPIRATION goto CUSTOM_EXPIRY
goto DEFAULT_SESSION

:DEFAULT_SESSION
"%PYTHON_EXE%" scripts\run_rth_option_evidence_session.py %IBKR_MODE% --limit 40 --output-dir output\rth_evidence_sessions --ranking-output-dir output\cross_ticker_rankings --collection-output-dir "%COLLECTION_DIR%" > "output\rth_evidence_sessions\console_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_TICKER
"%PYTHON_EXE%" scripts\run_rth_option_evidence_session.py %IBKR_MODE% --tickers "%TICKER%" --limit 40 --output-dir output\rth_evidence_sessions --ranking-output-dir output\cross_ticker_rankings --collection-output-dir "%COLLECTION_DIR%" > "output\rth_evidence_sessions\console_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_EXPIRY
"%PYTHON_EXE%" scripts\run_rth_option_evidence_session.py %IBKR_MODE% --expiration "%EXPIRATION%" --limit 40 --output-dir output\rth_evidence_sessions --ranking-output-dir output\cross_ticker_rankings --collection-output-dir "%COLLECTION_DIR%" > "output\rth_evidence_sessions\console_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_TICKER_EXPIRY
"%PYTHON_EXE%" scripts\run_rth_option_evidence_session.py %IBKR_MODE% --tickers "%TICKER%" --expiration "%EXPIRATION%" --limit 40 --output-dir output\rth_evidence_sessions --ranking-output-dir output\cross_ticker_rankings --collection-output-dir "%COLLECTION_DIR%" > "output\rth_evidence_sessions\console_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%
