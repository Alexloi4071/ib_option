@echo off
cd /d D:\option_trading_system
if not exist output\hourly_rth_sessions mkdir output\hourly_rth_sessions
python scripts\run_hourly_rth_scan_session.py --tickers MSFT META QQQ --expiration 2026-07-31 --interval-minutes 60 --wait-for-open
