# IBKR Advanced Data Utilization - API Documentation

## Overview

This document provides comprehensive API documentation for the IBKR Advanced Data Utilization system, including dark pool detection, large order tracking, liquidity monitoring, and short interest analysis.

## Module 35: Large Order Detector

### Purpose
Identify institutional block trades and track consecutive large orders.

### API

```python
from calculation_layer.module35_large_orders import LargeOrderDetector

detector = LargeOrderDetector()

signals = detector.detect_large_orders(
    ticker='NVDA',
    tick_stream=tick_data,
    vwap=500.0
)

for signal in signals:
    if signal.institutional_footprint:
        print(f"Institutional order: ${signal.order_value:,.0f}")
```

### Thresholds
- Block trade: >10,000 shares
- Institutional footprint: >$250,000 value
- Consecutive window: 5 minutes

## Module 36: Liquidity Monitor

### Purpose
Calculate volume acceleration and detect breakout/exhaustion signals.

### API

```python
from calculation_layer.module36_liquidity import LiquidityMonitor

monitor = LiquidityMonitor()

metrics = monitor.calculate_volume_acceleration(
    ticker='NVDA',
    volume_3min=100000,
    volume_5min=150000,
    volume_10min=250000,
    avg_volume_baseline=100000,
    price_breakout=True
)

if metrics.breakout_confirmed:
    print(f"Breakout confirmed: {metrics.acceleration_ratio:.2f}x")
```

### Thresholds
- Breakout confirmation: acceleration_ratio > 2.0
- Exhaustion signal: acceleration_ratio < 0.5 at new high

## Module 37: Short Interest Analyzer

### Purpose
Analyze shortable difficulty and calculate short squeeze potential.

### API

```python
from calculation_layer.module37_short_interest import ShortInterestAnalyzer

analyzer = ShortInterestAnalyzer()

data = analyzer.analyze_short_interest(
    ticker='GME',
    shortable_difficulty=3,
    shortable_shares=50000,
    price_trend='rising'
)

if data.short_squeeze_potential:
    print(f"Squeeze score: {data.squeeze_score:.0f}/100")
```

### Thresholds
- Squeeze potential: shares < 100,000 AND price rising
- Difficulty levels: 1=easy, 2=moderate, 3=hard, 4=unavailable

## Module 38: Dark Pool Detector

### Purpose
Detect institutional dark pool trading activity and surge conditions.

### API

```python
from calculation_layer.module38_dark_pool import DarkPoolDetector

detector = DarkPoolDetector()

data = detector.detect_dark_pool_activity(
    ticker='NVDA',
    rt_volume=1000000,
    rt_trade_volume=600000,
    vwap=500.0,
    current_price=502.5
)

if data.surge_detected:
    print(f"Dark pool surge: {data.dark_pool_pct:.1f}%")
```

### Thresholds
- Surge detection: >40% OR 2x historical average
- Buy/sell pressure: ±0.5% from VWAP

## Stream Manager

### Purpose
Manage concurrent IBKR data streams (max 15).

### API

```python
from data_layer.stream_manager import StreamManager

manager = StreamManager(max_concurrent=15)

# Add stream
stream = manager.add_stream('NVDA', 'tick_by_tick')

# Check health
health = manager.get_health_status()
print(f"Active: {health['active_count']}/{health['capacity']}")

# Remove stream
manager.remove_stream('NVDA')
```

## Database Schema

### Tables
- `dark_pool_signals`: Dark pool activity records
- `large_order_signals`: Large order detections
- `liquidity_signals`: Liquidity metrics
- `short_interest_signals`: Short interest data

### Indexes
All tables have indexes on:
- `(ticker, timestamp DESC)` for time-series queries
- Signal-specific fields for filtering

## Configuration

### Environment Variables
- `IBKR_HOST`: IBKR Gateway host (default: 127.0.0.1)
- `IBKR_PORT`: IBKR Gateway port (default: 4002)
- `MAX_CONCURRENT_STREAMS`: Stream limit (default: 15)

## Error Handling

All modules raise `ValueError` for invalid inputs:
- Empty ticker strings
- Negative volumes/shares
- Invalid difficulty levels
- Out-of-range values

## Performance

- Latency: <2 seconds per ticker
- Concurrent streams: Up to 15
- Memory: Optimized with deque for historical data
- Database: Indexed for fast queries

## Testing

Run all tests:
```bash
python -m pytest tests/ -v
```

Test coverage:
- Unit tests: 108 tests
- Integration tests: 19 tests
- Property tests: 5 tests
- Total: 132 tests, 100% passing
