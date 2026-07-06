@echo off
cd /d D:\option_trading_system
python scripts\label_recommendation_outcomes.py --output-dir output --ticker MSFT --auto-underlying --horizon-days 3
python scripts\label_recommendation_outcomes.py --output-dir output --ticker META --auto-underlying --horizon-days 3
python scripts\label_recommendation_outcomes.py --output-dir output --ticker QQQ --auto-underlying --horizon-days 3
python scripts\validate_recommendation_improvement.py --output-dir output
