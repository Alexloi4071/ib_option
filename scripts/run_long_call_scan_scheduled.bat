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
if not exist output\long_call_scans mkdir output\long_call_scans
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "RUN_STAMP=%%i"

if defined TICKER if defined EXPIRATION goto CUSTOM_TICKER_EXPIRY
if defined TICKER goto CUSTOM_TICKER
if defined EXPIRATION goto CUSTOM_EXPIRY
goto DEFAULT_SCAN

:DEFAULT_SCAN
"%PYTHON_EXE%" scripts\run_long_call_scan.py --tickers MU VZ NFLX MSFT %IBKR_MODE% --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_TICKER
"%PYTHON_EXE%" scripts\run_long_call_scan.py --tickers "%TICKER%" %IBKR_MODE% --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_EXPIRY
"%PYTHON_EXE%" scripts\run_long_call_scan.py --tickers MU VZ NFLX MSFT --expiration "%EXPIRATION%" %IBKR_MODE% --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%

:CUSTOM_TICKER_EXPIRY
"%PYTHON_EXE%" scripts\run_long_call_scan.py --tickers "%TICKER%" --expiration "%EXPIRATION%" %IBKR_MODE% --use-ibkr > "output\long_call_scans\scheduled_%RUN_STAMP%.log" 2>&1
set "RESULT=%ERRORLEVEL%"
exit /b %RESULT%
