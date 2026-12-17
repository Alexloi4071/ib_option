@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_EXE=%~dp0..\.venv3135\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

set "TICKER=%~1"
if defined TICKER goto ONE_TICKER

"%PYTHON_EXE%" scripts\label_recommendation_outcomes.py --output-dir output --ticker MSFT --auto-underlying --horizon-days 3
if errorlevel 1 exit /b %ERRORLEVEL%
"%PYTHON_EXE%" scripts\label_recommendation_outcomes.py --output-dir output --ticker META --auto-underlying --horizon-days 3
if errorlevel 1 exit /b %ERRORLEVEL%
"%PYTHON_EXE%" scripts\label_recommendation_outcomes.py --output-dir output --ticker QQQ --auto-underlying --horizon-days 3
if errorlevel 1 exit /b %ERRORLEVEL%
"%PYTHON_EXE%" scripts\validate_recommendation_improvement.py --output-dir output
exit /b %ERRORLEVEL%

:ONE_TICKER
"%PYTHON_EXE%" scripts\label_recommendation_outcomes.py --output-dir output --ticker "%TICKER%" --auto-underlying --horizon-days 3
if errorlevel 1 exit /b %ERRORLEVEL%
"%PYTHON_EXE%" scripts\validate_recommendation_improvement.py --output-dir output
exit /b %ERRORLEVEL%
