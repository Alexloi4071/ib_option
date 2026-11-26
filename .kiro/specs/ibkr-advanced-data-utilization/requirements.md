# Requirements Document: IBKR Advanced Data Utilization & Dark Pool Integration

## Overview

This feature increases IBKR data utilization from 33% to 80%+ by implementing seven new analysis modules focused on dark pool activity detection, short-term liquidity monitoring, and advanced market microstructure analysis. The system must integrate seamlessly with existing infrastructure while respecting IBKR's API limits.

## Business Requirements

### BR-1: Data Utilization Enhancement
**Priority**: Critical  
**Description**: Increase IBKR tick tag utilization from current 6/18 (33%) to at least 14/18 (80%+)  
**Rationale**: User has OPRA + Network A/B/C subscriptions but only uses 1/3 of available data  
**Success Criteria**: System actively uses Tick 48, 77, 63-65, 46, 89, 411, 165, 100-101

### BR-2: Dark Pool Activity Detection
**Priority**: Critical  
**Description**: Detect and analyze institutional dark pool trading activity in real-time  
**Rationale**: Dark pools represent 35-45% of US equity volume and provide leading indicators of institutional positioning  
**Success Criteria**: 
- Detect dark pool percentage >40% within 2 seconds
- Identify 2x historical average dark pool surges
- Infer buy/sell pressure using VWAP

### BR-3: Large Order Detection
**Priority**: High  
**Description**: Identify institutional block trades (>10K shares or >$250K value)  
**Rationale**: Large orders indicate institutional footprints and potential price movements  
**Success Criteria**:
- Detect block trades within 2 seconds of execution
- Track consecutive large orders within 5-minute windows
- Calculate VWAP deviation for each large order

### BR-4: Short-Term Liquidity Monitoring
**Priority**: High  
**Description**: Monitor volume acceleration across 3/5/10 minute windows  
**Rationale**: Volume acceleration confirms breakouts and detects exhaustion signals  
**Success Criteria**:
- Calculate acceleration ratio in real-time
- Detect breakout confirmation (volume >2x + price breakout)
- Identify exhaustion signals (new high but volume declining)

### BR-5: Short Squeeze Detection
**Priority**: High  
**Description**: Analyze short interest difficulty and detect short squeeze potential  
**Rationale**: Short squeezes create explosive price movements with high profit potential  
**Success Criteria**:
- Track shortable difficulty changes (easy→hard)
- Calculate squeeze score (0-100)
- Alert when shortable shares <100K and price rising

### BR-6: Backward Compatibility
**Priority**: Critical  
**Description**: All enhancements must not break existing functionality  
**Rationale**: System is production-ready with 38 modules already implemented  
**Success Criteria**:
- All existing tests pass
- No breaking changes to public APIs
- Existing scanner workflows continue to function

### BR-7: No Additional Costs
**Priority**: Critical  
**Description**: Implementation must use only existing IBKR subscriptions  
**Rationale**: User already pays for OPRA + Network A/B/C  
**Success Criteria**: Zero additional subscription fees required

## Functional Requirements

### FR-1: Tick-by-Tick Data Streaming
**Description**: Extend IBKRClient to support tick-by-tick data with exchange filtering  
**Inputs**: Contract, tick_type ('AllLast'), exchange_filter ('D' for dark pools)  
**Outputs**: Stream of TickByTickData objects with exchange, price, size, timestamp  
**Constraints**: Must respect IBKR's concurrent stream limit (5-15 streams)

### FR-2: Stream Manager
**Description**: Manage concurrent IBKR data streams to prevent quota violations  
**Inputs**: Ticker symbol, stream type  
**Outputs**: Stream handle or queued request  
**Constraints**: 
- Never exceed 15 concurrent streams
- Queue requests when at capacity
- Automatically remove completed streams
- Provide health monitoring

### FR-3: Dark Pool Activity Calculation
**Description**: Calculate dark pool percentage and detect surges  
**Inputs**: RT Volume (Tick 48), RT Trade Volume (Tick 77), VWAP, current price  
**Outputs**: DarkPoolData object with percentage, surge flag, buy/sell pressure  
**Constraints**:
- dark_pool_pct must be in range [0, 100]
- Surge detected if >40% OR >2x historical average
- Processing latency <100ms per tick

### FR-4: Large Order Detection
**Description**: Identify block trades from tick-by-tick stream  
**Inputs**: Tick stream, block_threshold (10000), value_threshold ($250000)  
**Outputs**: List of LargeOrderSignal objects  
**Constraints**:
- Track consecutive orders within 5-minute window
- Calculate VWAP deviation
- No duplicate signals for same timestamp

### FR-5: Volume Acceleration Calculation
**Description**: Calculate volume acceleration across multiple time windows  
**Inputs**: volume_3min (Tick 63), volume_5min (Tick 64), volume_10min (Tick 65)  
**Outputs**: LiquidityMetrics object with acceleration ratio and signals  
**Constraints**:
- Verify volume monotonicity (3min ≤ 5min ≤ 10min)
- Breakout confirmed if acceleration >2.0 AND price breakout
- Exhaustion if new high but acceleration <0.5

### FR-6: Short Interest Analysis
**Description**: Analyze shortable difficulty and calculate squeeze potential  
**Inputs**: shortable_difficulty (Tick 46), shortable_shares (Tick 89), price_trend  
**Outputs**: ShortInterestData object with squeeze score and potential flag  
**Constraints**:
- Squeeze potential if shares <100K AND price rising
- Squeeze score = (1 - shares/1M) * 100, capped at 100
- Track difficulty changes over time

### FR-7: Two-Stage Scanner Integration
**Description**: Integrate new modules into existing scanner workflow  
**Stage 1**: Batch historical screening (no stream quota)  
**Stage 2**: Real-time tick-by-tick monitoring (5-15 streams)  
**Constraints**:
- Stage 1 must complete before Stage 2
- Prioritize high-volume/high-gap candidates
- Total scan cycle time <15 seconds

### FR-8: Signal Aggregation
**Description**: Aggregate signals from all modules and prioritize  
**Inputs**: Signals from Modules 35, 36, 37, 38  
**Outputs**: Prioritized signal list with strength scores  
**Constraints**:
- No duplicate (ticker, timestamp) pairs
- Signals sorted by priority (1=critical, 4=low)
- Store in SQLite database

## Non-Functional Requirements

### NFR-1: Performance
- Scanner latency: <2 seconds per ticker
- Tick processing: <50ms per tick
- Memory usage: <500MB peak
- Stream startup: <500ms

### NFR-2: Reliability
- Error rate: <1% per module
- Automatic reconnection on IBKR disconnect
- Graceful degradation when data unavailable
- Maximum 3 retry attempts with exponential backoff

### NFR-3: Scalability
- Support 5-15 concurrent tickers
- Handle 100+ ticks per second per ticker
- Buffer capacity: 10,000 ticks
- Database write throughput: >20 signals/second

### NFR-4: Maintainability
- Code coverage: >90% for new modules
- API documentation for all public methods
- Logging at appropriate levels (DEBUG, INFO, WARNING, ERROR)
- Follow existing code patterns and conventions

### NFR-5: Security
- No credentials in logs or error messages
- Input validation for all user inputs
- Rate limiting: <50 requests/second to IBKR
- Parameterized database queries

## Data Requirements

### DR-1: IBKR Tick Tags
**Required Tags**: 48, 77, 63, 64, 65, 46, 89, 411, 165, 100, 101  
**Source**: OPRA + Network A/B/C subscriptions  
**Format**: Real-time tick data via reqMktData and reqTickByTickData  
**Retention**: 20-day rolling average for baseline calculations

### DR-2: Historical Data
**Purpose**: Baseline calculations for anomaly detection  
**Source**: IBKR reqHistoricalData  
**Period**: 20 trading days  
**Update Frequency**: Every 5 minutes  
**Storage**: In-memory cache with LRU eviction

### DR-3: Signal Storage
**Database**: SQLite  
**Tables**: dark_pool_signals, large_order_signals, liquidity_signals, short_interest_signals  
**Retention**: 30 days  
**Indexes**: (ticker, timestamp), (signal_type, strength)

## Integration Requirements

### IR-1: IBKRClient Extension
**File**: `data_layer/ibkr_client.py`  
**Changes**: Add req_tick_by_tick_data(), manage_streams() methods  
**Backward Compatibility**: Must not break existing methods

### IR-2: Scanner Service Integration
**File**: `scanner_service.py`  
**Changes**: Add two-stage scanner logic, integrate new modules  
**Backward Compatibility**: Existing scan workflows must continue to work

### IR-3: Module Integration
**Files**: `calculation_layer/module30_unusual_activity.py`, `module24_technical_direction.py`, `module34_volume_profile.py`  
**Changes**: Extend with new signal types  
**Backward Compatibility**: Existing analysis methods unchanged

### IR-4: Database Schema
**File**: `data_layer/sqlite_manager.py`  
**Changes**: Add new tables for dark pool, large orders, liquidity, short interest  
**Migration**: Automatic schema creation on first run

## Acceptance Criteria

### AC-1: Data Utilization
- [ ] IBKR tick tag utilization reaches 80%+ (14/18 tags)
- [ ] All 7 new modules actively use assigned tick tags
- [ ] No unused tick tags in configuration

### AC-2: Dark Pool Detection
- [ ] Detect dark pool percentage within 2 seconds
- [ ] Accuracy >70% validated against known events
- [ ] Buy/sell pressure inference matches VWAP logic

### AC-3: Large Order Detection
- [ ] Detect block trades >$250K within 2 seconds
- [ ] Track consecutive orders in 5-minute windows
- [ ] No false positives from aggregated small orders

### AC-4: Liquidity Monitoring
- [ ] Calculate volume acceleration in real-time
- [ ] Breakout confirmation accuracy >80%
- [ ] Exhaustion signal detection accuracy >75%

### AC-5: Short Squeeze Detection
- [ ] Squeeze score calculation matches formula
- [ ] Alert when shares <100K and price rising
- [ ] Track difficulty changes accurately

### AC-6: Performance
- [ ] Scanner handles 15 concurrent tickers
- [ ] Latency <2 seconds per ticker
- [ ] Memory usage <500MB peak
- [ ] No IBKR quota violations

### AC-7: Integration
- [ ] All existing tests pass
- [ ] No breaking changes to public APIs
- [ ] Scanner workflows function correctly
- [ ] Database migrations succeed

### AC-8: Testing
- [ ] Unit test coverage >90%
- [ ] Integration tests pass
- [ ] Property-based tests validate correctness properties
- [ ] End-to-end tests complete successfully

## Constraints

### Technical Constraints
- IBKR concurrent stream limit: 5-15 streams
- IBKR API rate limit: ~50 requests/second
- Python 3.9+ required
- ib_insync library dependency

### Business Constraints
- Zero additional subscription costs
- No breaking changes to existing system
- Implementation within 6 weeks
- Phased deployment (3 phases)

### Operational Constraints
- Must work with IBKR Gateway (not just TWS)
- Support both paper and live trading modes
- Graceful degradation when IBKR disconnected
- Logging must not impact performance

## Risks and Mitigations

### Risk 1: IBKR Stream Quota Exceeded
**Impact**: High - Connection termination  
**Probability**: Medium  
**Mitigation**: Implement StreamManager with hard limit enforcement

### Risk 2: Tick Data Latency
**Impact**: Medium - Delayed signals  
**Probability**: Low  
**Mitigation**: Optimize processing pipeline, use buffering

### Risk 3: Memory Leaks
**Impact**: High - System crash  
**Probability**: Low  
**Mitigation**: Implement periodic garbage collection, monitor memory

### Risk 4: Data Quality Issues
**Impact**: Medium - Incorrect signals  
**Probability**: Medium  
**Mitigation**: Validate all tick data, implement sanity checks

### Risk 5: Integration Bugs
**Impact**: High - System instability  
**Probability**: Medium  
**Mitigation**: Comprehensive testing, phased rollout, rollback plan

## Success Metrics

### Quantitative Metrics
1. IBKR data utilization: 33% → 80%+
2. Dark pool detection accuracy: >70%
3. Scanner latency: <2 seconds per symbol
4. Concurrent stream management: 5-15 streams
5. Memory efficiency: <500MB peak
6. Error rate: <1% per module
7. Test coverage: >90%

### Qualitative Metrics
1. Backward compatibility maintained
2. Code quality meets standards
3. Documentation complete
4. User feedback positive
5. System maintainability improved

---

**Document Version**: 1.0  
**Created**: 2026-03-06  
**Author**: Kiro AI Assistant  
**Status**: Approved - Ready for Task Breakdown
