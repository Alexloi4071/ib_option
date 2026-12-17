@echo off
setlocal
cd /d "%~dp0.."

set "PYTHON_EXE=%~dp0..\.venv3135\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

set "OUTPUT_DIR=%~1"
if not defined OUTPUT_DIR set "OUTPUT_DIR=output"
set "REPORT_DIR=%~2"
if not defined REPORT_DIR set "REPORT_DIR=docs\validation"

"%PYTHON_EXE%" scripts\validate_recommendation_improvement.py --output-dir "%OUTPUT_DIR%" --report-dir "%REPORT_DIR%"
exit /b %ERRORLEVEL%
