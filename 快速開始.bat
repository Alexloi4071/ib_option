@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "PYTHON_EXE=%~dp0.venv3135\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

set "IBKR_MODE=%~1"
if /I not "%IBKR_MODE%"=="--paper" if /I not "%IBKR_MODE%"=="--live" (
    echo 請明確指定連線模式：快速開始.bat --paper 或 快速開始.bat --live
    exit /b 2
)

echo ========================================
echo 期權分析系統 - 快速開始 (%IBKR_MODE%)
echo ========================================
echo.
echo 請選擇操作:
echo 1. 分析 AAPL
echo 2. 分析 MSFT
echo 3. 分析 TSLA
echo 4. 分析 NVDA
echo 5. 自定義股票代碼
echo 6. 查看幫助
echo 7. 退出
echo.
set /p "choice=請輸入選項 (1-7): "

if "%choice%"=="1" goto AAPL
if "%choice%"=="2" goto MSFT
if "%choice%"=="3" goto TSLA
if "%choice%"=="4" goto NVDA
if "%choice%"=="5" goto CUSTOM
if "%choice%"=="6" goto HELP
if "%choice%"=="7" exit /b 0
goto INVALID

:AAPL
"%PYTHON_EXE%" main.py --ticker AAPL %IBKR_MODE%
goto FINISH

:MSFT
"%PYTHON_EXE%" main.py --ticker MSFT %IBKR_MODE%
goto FINISH

:TSLA
"%PYTHON_EXE%" main.py --ticker TSLA %IBKR_MODE%
goto FINISH

:NVDA
"%PYTHON_EXE%" main.py --ticker NVDA %IBKR_MODE%
goto FINISH

:CUSTOM
set "ticker="
set /p "ticker=請輸入股票代碼 (例: AAPL): "
if not defined ticker goto INVALID
"%PYTHON_EXE%" main.py --ticker "%ticker%" %IBKR_MODE%
goto FINISH

:HELP
"%PYTHON_EXE%" main.py --help
goto FINISH

:INVALID
echo 無效的選項或股票代碼。
exit /b 2

:FINISH
set "RESULT=%ERRORLEVEL%"
echo.
echo 報告文件位置: output 資料夾
echo 日誌文件位置: logs 資料夾
pause
exit /b %RESULT%
