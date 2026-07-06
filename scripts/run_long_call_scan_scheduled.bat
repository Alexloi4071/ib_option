@echo off
cd /d D:\option_trading_system
if not exist output\long_call_scans mkdir output\long_call_scans
python scripts\run_long_call_scan.py --tickers MU VZ NFLX MSFT --expiration 2026-07-17 --paper --use-ibkr > output\long_call_scans\scheduled_20260612_2130.log 2>&1
