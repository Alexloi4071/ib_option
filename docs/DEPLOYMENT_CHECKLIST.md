> **Historical / Superseded (H-16, 2026-12-20)**: This historical checklist predates the G-01..G-30 and H-01..H-18 hardening follow-ups. Do not deploy legacy Web UI or unverified sessions; see `output/verify/followup/` for current state.

# Deployment Checklist - IBKR Advanced Data Utilization

## Pre-Deployment

### Code Quality
- [x] All unit tests passing (108/108)
- [x] All integration tests passing (19/19)
- [x] All property tests passing (5/5)
- [x] Code review completed
- [x] No critical bugs or issues

### Configuration
- [ ] Environment variables configured
- [ ] Database migrations applied
- [ ] IBKR Gateway connection tested
- [ ] Stream quota limits verified (max 15)
- [ ] Logging configured

### Documentation
- [x] API documentation complete
- [x] Usage examples provided
- [x] Configuration guide available
- [x] Troubleshooting guide created

## Deployment Steps

### 1. Database Migration
```bash
sqlite3 trading.db < database/migrations/add_advanced_signals_tables.sql
```

### 2. Verify Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run Test Suite
```bash
python -m pytest tests/ -v
```

### 4. Start Paper Trading
- Deploy to paper trading environment
- Monitor for 7 days
- Verify all signals are generated correctly

### 5. Production Deployment
- Deploy to live environment
- Enable monitoring and alerting
- Verify performance metrics

## Post-Deployment

### Monitoring
- [ ] Stream manager health checks
- [ ] Signal generation rates
- [ ] Database performance
- [ ] Memory usage
- [ ] API latency (<2s per ticker)

### Rollback Plan
1. Stop new stream allocations
2. Complete active streams
3. Revert database migrations
4. Restore previous code version
5. Verify system stability

## Known Limitations
- Maximum 15 concurrent tick-by-tick streams
- Requires OPRA + Network A/B/C subscriptions
- Historical data limited to 20-day window
- Windows emoji encoding issues (fixed with text replacements)

## Success Criteria
- All 132 tests passing
- Latency <2 seconds per ticker
- No memory leaks
- Stream quota never exceeded
- All signals stored in database
- Backward compatibility maintained
