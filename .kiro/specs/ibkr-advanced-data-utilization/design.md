# Design Document: IBKR Advanced Data Utilization & Dark Pool Integration

## Overview

This feature dramatically increases IBKR data utilization from 33% (6/18 tick tags) to 80%+ by implementing seven new analysis modules focused on dark pool activity detection, short-term liquidity monitoring, and advanced market microstructure analysis. The system uses a two-stage scanner architecture to respect IBKR's concurrent stream limits while providing real-time institutional footprint detection and short squeeze identification. All enhancements integrate seamlessly with the existing option_trading_system infrastructure, requiring no additional subscription costs beyond the user's current OPRA + Network A/B/C subscriptions.

## Architecture

```mermaid
graph TB
    subgraph "Stage 1: Batch Historical Screening"
        A[Scanner Service] --> B[Historical Data Fetcher]
        B --> C[Volume Profile Analyzer]
        C --> D[Candidate Filter]
    end
    
    subgraph "Stage 2: Real-Time Monitoring"
        D --> E[Stream Manager<br/>5-15 concurrent]
        E --> F1[Module 38<br/>Dark Pool]
        E --> F2[Module 35<br/>Large Orders]
        E --> F3[Module 36<br/>Liquidity]
        E --> F4[Module 37<br/>Short Interest]
        E --> F5[Module 18+<br/>RT HV]
        E --> F6[Module 1+<br/>52W High/Low]
        E --> F7[Module 14+<br/>Options Flow]
    end
    
    subgraph "Data Layer"
        G[IBKRClient] --> H[reqTickByTickData]
        G --> I[reqMktData + GenericTicks]
        H --> J[Exchange Filter<br/>FINRA ADF]
        I --> K[Tick Tag Parser]
    end
    
    subgraph "Integration Points"
        F1 --> L[UnusualActivityAnalyzer]
        F2 --> L
        F3 --> M[TechnicalDirectionAnalyzer]
        F4 --> M
        F5 --> N[VolumeProfileAnalyzer]
        F6 --> N
        F7 --> L
    end
    
    L --> O[Scanner Results]
    M --> O
    N --> O
    O --> P[Report Generator]


## Main Algorithm/Workflow

```mermaid
sequenceDiagram
    participant Scanner as Scanner Service
    participant Stage1 as Stage 1: Batch
    participant Stage2 as Stage 2: Streams
    participant IBKR as IBKR Client
    participant Modules as Analysis Modules
    participant DB as SQLite DB
    
    Scanner->>Stage1: Start scan cycle
    Stage1->>IBKR: reqHistoricalData (no quota)
    IBKR-->>Stage1: Historical bars
    Stage1->>Stage1: Filter candidates (volume, gap)
    Stage1-->>Scanner: Top 5-15 candidates
    
    Scanner->>Stage2: Monitor candidates
    Stage2->>IBKR: reqTickByTickData (5-15 streams)
    Stage2->>IBKR: reqMktData + GenericTicks
    
    loop Real-time tick processing
        IBKR-->>Stage2: Tick 48 (RT Volume)
        IBKR-->>Stage2: Tick 77 (RT Trade Volume)
        IBKR-->>Stage2: Tick 63-65 (Short-term Vol)
        IBKR-->>Stage2: Tick 46, 89 (Shortable)
        
        Stage2->>Modules: Module 38: Dark Pool Detection
        Modules->>Modules: Calculate Dark Pool %
        Modules->>Modules: Detect surges (>40% or 2x avg)
        
        Stage2->>Modules: Module 35: Large Order Detection
        Modules->>Modules: Monitor block trades (>10K shares)
        Modules->>Modules: Track consecutive orders
        
        Stage2->>Modules: Module 36: Liquidity Monitor
        Modules->>Modules: Calculate volume acceleration
        Modules->>Modules: Detect breakout confirmation
        
        Stage2->>Modules: Module 37: Short Interest
        Modules->>Modules: Track shortable difficulty
        Modules->>Modules: Detect short squeeze potential
        
        Modules-->>Scanner: Signals + Alerts
    end
    
    Scanner->>DB: Store results
    Scanner->>Scanner: Generate reports


## Core Interfaces/Types

```python
# Enhanced IBKR Client Interface
class IBKRClientEnhanced:
    def req_tick_by_tick_data(
        self, 
        contract: Contract, 
        tick_type: str,  # 'Last', 'AllLast', 'BidAsk', 'MidPoint'
        exchange_filter: str = None  # 'D' for FINRA ADF (dark pools)
    ) -> TickByTickStream
    
    def get_generic_tick_data(
        self, 
        contract: Contract,
        tick_tags: str  # e.g., "233,375,595,46,89,411,165"
    ) -> Dict[int, Any]
    
    def manage_concurrent_streams(self) -> StreamManager

# Dark Pool Data Structure
class DarkPoolData:
    ticker: str
    timestamp: datetime
    dark_volume: int
    total_volume: int
    dark_pool_pct: float
    vwap: float
    price: float
    buy_sell_pressure: str  # 'buy', 'sell', 'neutral'
    surge_detected: bool
    surge_ratio: float  # Current vs average

# Large Order Detection
class LargeOrderSignal:
    ticker: str
    timestamp: datetime
    order_size: int
    order_value: float
    price: float
    consecutive_count: int
    institutional_footprint: bool
    vwap_deviation: float


# Short-Term Liquidity Data
class LiquidityMetrics:
    ticker: str
    timestamp: datetime
    volume_3min: int
    volume_5min: int
    volume_10min: int
    acceleration_ratio: float  # 3min vs 5min vs 10min
    breakout_confirmed: bool
    exhaustion_signal: bool
    avg_volume_baseline: int

# Short Interest Data
class ShortInterestData:
    ticker: str
    timestamp: datetime
    shortable_difficulty: str  # 'easy', 'moderate', 'hard', 'unavailable'
    shortable_shares: int
    difficulty_change: str  # 'easier', 'harder', 'unchanged'
    short_squeeze_potential: bool
    squeeze_score: float  # 0-100


## Key Functions with Formal Specifications

### Function 1: detect_dark_pool_activity()

```python
def detect_dark_pool_activity(
    ticker: str,
    rt_volume: int,  # Tick 48
    rt_trade_volume: int,  # Tick 77
    vwap: float,
    current_price: float,
    historical_avg: float
) -> DarkPoolData
```

**Preconditions:**
- `ticker` is non-empty string
- `rt_volume >= 0` and `rt_trade_volume >= 0`
- `vwap > 0` and `current_price > 0`
- `historical_avg >= 0`

**Postconditions:**
- Returns valid `DarkPoolData` object
- `dark_pool_pct = (rt_volume - rt_trade_volume) / rt_volume * 100`
- `surge_detected = True` if `dark_pool_pct > 40` OR `dark_volume > 2 * historical_avg`
- `buy_sell_pressure` determined by comparing `current_price` to `vwap`
- No side effects on input parameters

**Loop Invariants:** N/A (no loops in function)


### Function 2: detect_large_orders()

```python
def detect_large_orders(
    ticker: str,
    tick_stream: TickByTickStream,
    block_threshold: int = 10000,
    value_threshold: float = 250000.0,
    time_window: int = 300  # 5 minutes in seconds
) -> List[LargeOrderSignal]
```

**Preconditions:**
- `ticker` is non-empty string
- `tick_stream` is valid and active
- `block_threshold > 0` and `value_threshold > 0`
- `time_window > 0`

**Postconditions:**
- Returns list of `LargeOrderSignal` objects
- Each signal has `order_size >= block_threshold` OR `order_value >= value_threshold`
- `consecutive_count` tracks orders within `time_window`
- `institutional_footprint = True` if `order_value >= value_threshold`
- Signals sorted by timestamp descending

**Loop Invariants:**
- All processed ticks are within `time_window` from current time
- `consecutive_count` is accurate for each signal
- No duplicate signals for same timestamp


### Function 3: calculate_volume_acceleration()

```python
def calculate_volume_acceleration(
    ticker: str,
    volume_3min: int,  # Tick 63
    volume_5min: int,  # Tick 64
    volume_10min: int,  # Tick 65
    avg_volume_baseline: int
) -> LiquidityMetrics
```

**Preconditions:**
- `ticker` is non-empty string
- `volume_3min >= 0`, `volume_5min >= 0`, `volume_10min >= 0`
- `avg_volume_baseline > 0`
- `volume_3min <= volume_5min <= volume_10min` (cumulative volumes)

**Postconditions:**
- Returns valid `LiquidityMetrics` object
- `acceleration_ratio = (volume_3min / 3) / (volume_10min / 10)`
- `breakout_confirmed = True` if `acceleration_ratio > 2.0` AND price breakout detected
- `exhaustion_signal = True` if new high but `acceleration_ratio < 0.5`
- No mutations to input parameters

**Loop Invariants:** N/A (no loops in function)


### Function 4: analyze_short_interest()

```python
def analyze_short_interest(
    ticker: str,
    shortable_difficulty: int,  # Tick 46: 1=easy, 2=moderate, 3=hard
    shortable_shares: int,  # Tick 89
    previous_difficulty: int,
    price_trend: str  # 'rising', 'falling', 'flat'
) -> ShortInterestData
```

**Preconditions:**
- `ticker` is non-empty string
- `shortable_difficulty` in {1, 2, 3}
- `shortable_shares >= 0`
- `previous_difficulty` in {1, 2, 3} or None
- `price_trend` in {'rising', 'falling', 'flat'}

**Postconditions:**
- Returns valid `ShortInterestData` object
- `difficulty_change` determined by comparing to `previous_difficulty`
- `short_squeeze_potential = True` if `shortable_shares < 100000` AND `price_trend == 'rising'`
- `squeeze_score` calculated as `(1 - shortable_shares/1000000) * 100` capped at 100
- No side effects on input parameters

**Loop Invariants:** N/A (no loops in function)


## Algorithmic Pseudocode

### Main Processing Algorithm

```pascal
ALGORITHM processAdvancedDataUtilization(ticker)
INPUT: ticker of type String
OUTPUT: analysis_results of type AnalysisResults

BEGIN
  ASSERT ticker ≠ NULL AND ticker ≠ ""
  
  // Step 1: Initialize data streams
  stream_manager ← initializeStreamManager()
  ASSERT stream_manager.concurrent_count ≤ 15
  
  // Step 2: Request tick-by-tick data with exchange filter
  tick_stream ← ibkr_client.reqTickByTickData(
    contract=createContract(ticker),
    tick_type='AllLast',
    exchange_filter='D'  // FINRA ADF for dark pools
  )
  
  // Step 3: Request generic tick data
  generic_ticks ← ibkr_client.reqMktData(
    contract=createContract(ticker),
    tick_tags="233,375,595,46,89,411,165,100,101"
  )
  
  // Step 4: Initialize analysis modules
  dark_pool_analyzer ← Module38()
  large_order_detector ← Module35()
  liquidity_monitor ← Module36()
  short_interest_analyzer ← Module37()
  
  // Step 5: Process real-time ticks with loop invariant
  results ← emptyList()
  WHILE stream_manager.is_active() DO
    ASSERT stream_manager.concurrent_count ≤ 15
    
    tick ← tick_stream.next()
    IF tick = NULL THEN
      CONTINUE
    END IF
    
    // Module 38: Dark Pool Detection
    IF tick.has_tag(48) AND tick.has_tag(77) THEN
      dark_pool_data ← dark_pool_analyzer.detect(
        rt_volume=tick.get_tag(48),
        rt_trade_volume=tick.get_tag(77),
        vwap=calculateVWAP(tick_stream),
        current_price=tick.price
      )
      
      IF dark_pool_data.surge_detected THEN
        results.add(dark_pool_data)
      END IF
    END IF
    
    // Module 35: Large Order Detection
    large_orders ← large_order_detector.detect(tick_stream)
    FOR EACH order IN large_orders DO
      IF order.order_value ≥ 250000 THEN
        results.add(order)
      END IF
    END FOR
    
    // Module 36: Liquidity Monitoring
    IF tick.has_tags(63, 64, 65) THEN
      liquidity ← liquidity_monitor.calculate(
        volume_3min=tick.get_tag(63),
        volume_5min=tick.get_tag(64),
        volume_10min=tick.get_tag(65)
      )
      
      IF liquidity.breakout_confirmed OR liquidity.exhaustion_signal THEN
        results.add(liquidity)
      END IF
    END IF
    
    // Module 37: Short Interest Analysis
    IF tick.has_tags(46, 89) THEN
      short_data ← short_interest_analyzer.analyze(
        shortable_difficulty=tick.get_tag(46),
        shortable_shares=tick.get_tag(89),
        price_trend=determineTrend(tick_stream)
      )
      
      IF short_data.short_squeeze_potential THEN
        results.add(short_data)
      END IF
    END IF
  END WHILE
  
  // Step 6: Aggregate and return results
  ASSERT results.all_valid()
  RETURN aggregateResults(results)
END
```

**Preconditions:**
- ticker is valid and non-empty
- IBKR connection is established
- Stream manager has capacity for new streams
- All analysis modules are initialized

**Postconditions:**
- All results are valid and complete
- Stream manager concurrent count never exceeds 15
- All tick data is processed in order
- Results are aggregated and sorted by priority

**Loop Invariants:**
- Stream manager concurrent count ≤ 15 throughout execution
- All processed ticks are valid and timestamped
- Results list contains only valid analysis objects
- No duplicate signals for same ticker and timestamp


### Two-Stage Scanner Algorithm

```pascal
ALGORITHM twoStageScanner(watchlist)
INPUT: watchlist of type List<String>
OUTPUT: monitored_tickers of type List<String>

BEGIN
  // Stage 1: Batch Historical Screening (No stream quota)
  candidates ← emptyList()
  
  FOR EACH ticker IN watchlist DO
    historical_data ← ibkr_client.reqHistoricalData(
      ticker=ticker,
      duration='1 D',
      bar_size='5 mins'
    )
    
    // Filter by volume and gap criteria
    IF meetsVolumeThreshold(historical_data) AND
       meetsGapThreshold(historical_data) THEN
      candidates.add(ticker)
    END IF
  END FOR
  
  // Limit to top candidates to respect stream quota
  top_candidates ← selectTopN(candidates, N=15)
  
  // Stage 2: Real-time Tick-by-Tick Monitoring
  stream_manager ← initializeStreamManager(max_concurrent=15)
  
  FOR EACH ticker IN top_candidates DO
    IF stream_manager.concurrent_count < 15 THEN
      stream ← stream_manager.add_stream(ticker)
      processAdvancedDataUtilization(ticker)
    ELSE
      // Wait for a stream to complete before adding new one
      stream_manager.wait_for_slot()
      stream ← stream_manager.add_stream(ticker)
      processAdvancedDataUtilization(ticker)
    END IF
  END FOR
  
  RETURN top_candidates
END
```

**Preconditions:**
- watchlist is non-empty list of valid tickers
- IBKR connection is established
- Historical data API is available (no quota limits)

**Postconditions:**
- Returns list of monitored tickers (max 15)
- All tickers meet volume and gap thresholds
- Stream manager never exceeds 15 concurrent streams
- Stage 1 completes before Stage 2 begins

**Loop Invariants:**
- Stage 1: All processed tickers are from watchlist
- Stage 2: concurrent_count ≤ 15 at all times
- All streams are properly initialized and tracked


### Dark Pool Detection Algorithm

```pascal
ALGORITHM detectDarkPoolActivity(ticker, rt_volume, rt_trade_volume, vwap, price)
INPUT: ticker, rt_volume, rt_trade_volume, vwap, price
OUTPUT: dark_pool_data of type DarkPoolData

BEGIN
  ASSERT rt_volume ≥ 0 AND rt_trade_volume ≥ 0
  ASSERT vwap > 0 AND price > 0
  
  // Calculate dark pool volume (unreported trades)
  dark_volume ← rt_volume - rt_trade_volume
  
  // Calculate dark pool percentage
  IF rt_volume > 0 THEN
    dark_pool_pct ← (dark_volume / rt_volume) * 100
  ELSE
    dark_pool_pct ← 0
  END IF
  
  // Get historical average for comparison
  historical_avg ← getHistoricalAverage(ticker, window=20)
  
  // Detect surge conditions
  surge_detected ← FALSE
  surge_ratio ← 0
  
  IF dark_pool_pct > 40 THEN
    surge_detected ← TRUE
    surge_ratio ← dark_pool_pct / 40
  ELSE IF dark_volume > 2 * historical_avg THEN
    surge_detected ← TRUE
    surge_ratio ← dark_volume / historical_avg
  END IF
  
  // Infer buy/sell pressure using VWAP
  IF price > vwap * 1.005 THEN
    pressure ← 'buy'
  ELSE IF price < vwap * 0.995 THEN
    pressure ← 'sell'
  ELSE
    pressure ← 'neutral'
  END IF
  
  // Create result object
  result ← DarkPoolData(
    ticker=ticker,
    timestamp=now(),
    dark_volume=dark_volume,
    total_volume=rt_volume,
    dark_pool_pct=dark_pool_pct,
    vwap=vwap,
    price=price,
    buy_sell_pressure=pressure,
    surge_detected=surge_detected,
    surge_ratio=surge_ratio
  )
  
  ASSERT result.dark_pool_pct ≥ 0 AND result.dark_pool_pct ≤ 100
  RETURN result
END
```

**Preconditions:**
- All numeric inputs are non-negative
- vwap and price are positive
- ticker is valid string

**Postconditions:**
- dark_pool_pct is between 0 and 100
- surge_detected is boolean
- buy_sell_pressure is one of {'buy', 'sell', 'neutral'}
- No side effects on inputs

**Loop Invariants:** N/A (no loops)


## Example Usage

```python
# Example 1: Initialize enhanced IBKR client
from data_layer.ibkr_client_enhanced import IBKRClientEnhanced

client = IBKRClientEnhanced(
    host="127.0.0.1",
    port=4002,
    client_id=105
)
client.connect()

# Enable advanced tick tags
client.enable_advanced_ticks([
    "233",  # RT Volume (Tick 48)
    "375",  # RT Trade Volume (Tick 77)
    "595",  # Short-term volume (Tick 63-65)
    "236",  # Shortable status (Tick 46, 89)
    "411",  # RT Historical Volatility (Tick 58)
    "165",  # 52-week high/low (Tick 15-21)
    "100",  # Call/Put volume (Tick 29, 30)
    "101"   # Call/Put OI (Tick 27, 28)
])

# Example 2: Detect dark pool activity
from calculation_layer.module38_dark_pool import DarkPoolDetector

detector = DarkPoolDetector(client)
contract = Stock("NVDA", "SMART", "USD")

# Start tick-by-tick monitoring with exchange filter
stream = client.req_tick_by_tick_data(
    contract=contract,
    tick_type='AllLast',
    exchange_filter='D'  # FINRA ADF only
)

for tick in stream:
    dark_pool_data = detector.detect_dark_pool_activity(
        ticker="NVDA",
        rt_volume=tick.get_tag(48),
        rt_trade_volume=tick.get_tag(77),
        vwap=tick.vwap,
        current_price=tick.price
    )
    
    if dark_pool_data.surge_detected:
        print(f"🚨 Dark Pool Surge: {dark_pool_data.dark_pool_pct:.1f}% "
              f"({dark_pool_data.buy_sell_pressure} pressure)")

# Example 3: Monitor large orders
from calculation_layer.module35_large_orders import LargeOrderDetector

order_detector = LargeOrderDetector(client)
signals = order_detector.detect_large_orders(
    ticker="TSLA",
    tick_stream=stream,
    block_threshold=10000,
    value_threshold=250000
)

for signal in signals:
    if signal.institutional_footprint:
        print(f"💰 Institutional Order: {signal.order_size:,} shares "
              f"(${signal.order_value:,.0f})")

# Example 4: Calculate volume acceleration
from calculation_layer.module36_liquidity import LiquidityMonitor

liquidity = LiquidityMonitor(client)
metrics = liquidity.calculate_volume_acceleration(
    ticker="AAPL",
    volume_3min=tick.get_tag(63),
    volume_5min=tick.get_tag(64),
    volume_10min=tick.get_tag(65),
    avg_volume_baseline=1000000
)

if metrics.breakout_confirmed:
    print(f"📈 Breakout Confirmed: {metrics.acceleration_ratio:.2f}x acceleration")
elif metrics.exhaustion_signal:
    print(f"⚠️ Exhaustion Signal: Volume declining at new high")

# Example 5: Analyze short interest
from calculation_layer.module37_short_interest import ShortInterestAnalyzer

short_analyzer = ShortInterestAnalyzer(client)
short_data = short_analyzer.analyze_short_interest(
    ticker="GME",
    shortable_difficulty=tick.get_tag(46),
    shortable_shares=tick.get_tag(89),
    previous_difficulty=2,
    price_trend='rising'
)

if short_data.short_squeeze_potential:
    print(f"🚀 Short Squeeze Potential: {short_data.squeeze_score:.0f}/100 "
          f"({short_data.shortable_shares:,} shares available)")

# Example 6: Two-stage scanner integration
from scanner_service import ScannerService

scanner = ScannerService()
await scanner.connect()

# Stage 1: Batch screening
watchlist = ["NVDA", "TSLA", "AAPL", "AMD", "MSFT", "GOOGL", "META", "AMZN"]
candidates = await scanner.stage1_batch_screening(watchlist)
print(f"Stage 1: {len(candidates)} candidates selected")

# Stage 2: Real-time monitoring
await scanner.stage2_realtime_monitoring(candidates)
```


## Correctness Properties

### Universal Quantification Statements

**Property 1: Stream Quota Compliance**
```
∀ t ∈ Time: concurrent_streams(t) ≤ 15
```
The system never exceeds IBKR's concurrent stream limit at any point in time.

**Property 2: Dark Pool Percentage Bounds**
```
∀ d ∈ DarkPoolData: 0 ≤ d.dark_pool_pct ≤ 100
```
Dark pool percentage is always within valid range [0, 100].

**Property 3: Volume Monotonicity**
```
∀ t ∈ Ticker: volume_3min(t) ≤ volume_5min(t) ≤ volume_10min(t)
```
Cumulative volumes are monotonically increasing over time windows.

**Property 4: Large Order Threshold**
```
∀ o ∈ LargeOrderSignal: o.order_size ≥ 10000 ∨ o.order_value ≥ 250000
```
All large order signals meet at least one threshold criterion.

**Property 5: Short Squeeze Score Bounds**
```
∀ s ∈ ShortInterestData: 0 ≤ s.squeeze_score ≤ 100
```
Short squeeze scores are normalized to [0, 100] range.

**Property 6: Tick Tag Availability**
```
∀ m ∈ Module: required_tags(m) ⊆ enabled_tags(client)
```
All modules have access to their required tick tags.

**Property 7: Data Freshness**
```
∀ d ∈ AnalysisData: timestamp(d) ≥ current_time - max_latency
```
All analysis data is within acceptable latency threshold (2 seconds).

**Property 8: Signal Uniqueness**
```
∀ s1, s2 ∈ Signals: (s1.ticker = s2.ticker ∧ s1.timestamp = s2.timestamp) ⟹ s1 = s2
```
No duplicate signals for same ticker and timestamp.

**Property 9: VWAP Pressure Consistency**
```
∀ d ∈ DarkPoolData: 
  (d.price > d.vwap * 1.005 ⟹ d.buy_sell_pressure = 'buy') ∧
  (d.price < d.vwap * 0.995 ⟹ d.buy_sell_pressure = 'sell')
```
Buy/sell pressure inference is consistent with VWAP relationship.

**Property 10: Surge Detection Logic**
```
∀ d ∈ DarkPoolData: 
  d.surge_detected ⟺ (d.dark_pool_pct > 40 ∨ d.dark_volume > 2 * historical_avg)
```
Surge detection follows defined criteria exactly.


## Components and Interfaces

### Component 1: IBKRClientEnhanced

**Purpose**: Extended IBKR client with tick-by-tick data support and advanced tick tag management

**Interface**:
```python
class IBKRClientEnhanced(IBKRClient):
    def req_tick_by_tick_data(
        self,
        contract: Contract,
        tick_type: str,
        exchange_filter: Optional[str] = None
    ) -> TickByTickStream
    
    def enable_advanced_ticks(self, tick_tags: List[str]) -> None
    
    def get_tick_value(self, ticker: str, tick_id: int) -> Any
    
    def manage_streams(self) -> StreamManager
```

**Responsibilities**:
- Establish tick-by-tick data streams with exchange filtering
- Parse and distribute tick tag data to modules
- Enforce concurrent stream limits (5-15 max)
- Handle connection errors and reconnection logic
- Provide tick data buffering for analysis modules

### Component 2: StreamManager

**Purpose**: Manages concurrent IBKR data streams to respect API limits

**Interface**:
```python
class StreamManager:
    def add_stream(self, ticker: str, stream_type: str) -> Stream
    
    def remove_stream(self, ticker: str) -> None
    
    def get_concurrent_count(self) -> int
    
    def wait_for_slot(self, timeout: int = 30) -> bool
    
    def get_active_streams(self) -> List[Stream]
```

**Responsibilities**:
- Track active stream count (never exceed 15)
- Queue stream requests when at capacity
- Automatically remove completed streams
- Provide stream health monitoring
- Log stream lifecycle events


### Component 3: Module38_DarkPoolDetector

**Purpose**: Detect and analyze dark pool trading activity

**Interface**:
```python
class DarkPoolDetector:
    def detect_dark_pool_activity(
        self,
        ticker: str,
        rt_volume: int,
        rt_trade_volume: int,
        vwap: float,
        current_price: float
    ) -> DarkPoolData
    
    def calculate_historical_average(
        self,
        ticker: str,
        window: int = 20
    ) -> float
    
    def infer_buy_sell_pressure(
        self,
        price: float,
        vwap: float
    ) -> str
```

**Responsibilities**:
- Calculate dark pool volume (RT Volume - RT Trade Volume)
- Detect surge conditions (>40% ratio or 2x average)
- Infer institutional buy/sell pressure using VWAP
- Maintain historical baseline for comparison
- Generate alerts for significant dark pool activity

### Component 4: Module35_LargeOrderDetector

**Purpose**: Identify institutional block trades and large orders

**Interface**:
```python
class LargeOrderDetector:
    def detect_large_orders(
        self,
        ticker: str,
        tick_stream: TickByTickStream,
        block_threshold: int = 10000,
        value_threshold: float = 250000.0
    ) -> List[LargeOrderSignal]
    
    def track_consecutive_orders(
        self,
        ticker: str,
        time_window: int = 300
    ) -> int
    
    def calculate_vwap_deviation(
        self,
        order_price: float,
        vwap: float
    ) -> float
```

**Responsibilities**:
- Monitor tick-by-tick data for block trades (>10K shares)
- Track consecutive large orders within 5-minute window
- Identify institutional footprints (>$250K orders)
- Calculate price deviation from VWAP
- Alert on unusual order patterns


### Component 5: Module36_LiquidityMonitor

**Purpose**: Monitor short-term liquidity and volume acceleration

**Interface**:
```python
class LiquidityMonitor:
    def calculate_volume_acceleration(
        self,
        ticker: str,
        volume_3min: int,
        volume_5min: int,
        volume_10min: int,
        avg_volume_baseline: int
    ) -> LiquidityMetrics
    
    def detect_breakout_confirmation(
        self,
        acceleration_ratio: float,
        price_breakout: bool
    ) -> bool
    
    def detect_exhaustion_signal(
        self,
        price_at_high: bool,
        acceleration_ratio: float
    ) -> bool
```

**Responsibilities**:
- Calculate volume acceleration (3min vs 5min vs 10min)
- Detect breakout confirmation (volume >2x + price breakout)
- Identify exhaustion signals (new high but volume shrinking)
- Provide real-time liquidity metrics
- Alert on significant liquidity changes

### Component 6: Module37_ShortInterestAnalyzer

**Purpose**: Analyze short interest and detect short squeeze potential

**Interface**:
```python
class ShortInterestAnalyzer:
    def analyze_short_interest(
        self,
        ticker: str,
        shortable_difficulty: int,
        shortable_shares: int,
        previous_difficulty: Optional[int],
        price_trend: str
    ) -> ShortInterestData
    
    def calculate_squeeze_score(
        self,
        shortable_shares: int,
        price_trend: str
    ) -> float
    
    def track_difficulty_changes(
        self,
        ticker: str,
        current_difficulty: int
    ) -> str
```

**Responsibilities**:
- Track shortable difficulty level changes (easy→hard)
- Monitor shortable shares availability
- Detect short squeeze potential (shares <100K + rising price)
- Calculate squeeze score (0-100)
- Alert on significant short interest changes


## Data Models

### Model 1: TickByTickData

```python
class TickByTickData:
    ticker: str
    timestamp: datetime
    price: float
    size: int
    exchange: str  # 'D' for FINRA ADF (dark pools)
    tick_type: str  # 'Last', 'AllLast', 'BidAsk', 'MidPoint'
    tick_tags: Dict[int, Any]  # Tag ID -> Value mapping
    
    def get_tag(self, tag_id: int) -> Any
    def has_tag(self, tag_id: int) -> bool
    def has_tags(self, *tag_ids: int) -> bool
```

**Validation Rules**:
- ticker must be non-empty string
- timestamp must be valid datetime
- price must be positive
- size must be non-negative
- exchange must be valid exchange code
- tick_tags must be valid dictionary

### Model 2: StreamMetadata

```python
class StreamMetadata:
    ticker: str
    stream_id: int
    start_time: datetime
    last_update: datetime
    tick_count: int
    status: str  # 'active', 'paused', 'completed', 'error'
    error_message: Optional[str]
    
    def is_active(self) -> bool
    def get_uptime(self) -> timedelta
    def get_tick_rate(self) -> float  # ticks per second
```

**Validation Rules**:
- stream_id must be unique positive integer
- start_time must be before last_update
- tick_count must be non-negative
- status must be one of defined values
- error_message required if status is 'error'


### Model 3: AnalysisSignal

```python
class AnalysisSignal:
    ticker: str
    timestamp: datetime
    module_id: str  # 'module38', 'module35', etc.
    signal_type: str  # 'dark_pool_surge', 'large_order', etc.
    strength: float  # 0-100
    data: Dict[str, Any]  # Module-specific data
    priority: int  # 1=critical, 2=high, 3=medium, 4=low
    
    def to_dict(self) -> Dict[str, Any]
    def is_critical(self) -> bool
    def get_description(self) -> str
```

**Validation Rules**:
- ticker must be non-empty string
- timestamp must be valid datetime
- module_id must match existing module
- strength must be in range [0, 100]
- priority must be in range [1, 4]
- data must be JSON-serializable

### Model 4: ScannerState

```python
class ScannerState:
    stage: int  # 1 or 2
    active_tickers: List[str]
    stream_count: int
    last_scan_time: datetime
    total_signals: int
    status: str  # 'idle', 'stage1', 'stage2', 'error'
    
    def can_add_stream(self) -> bool
    def get_available_slots(self) -> int
    def update_metrics(self) -> None
```

**Validation Rules**:
- stage must be 1 or 2
- stream_count must be in range [0, 15]
- active_tickers length must equal stream_count
- status must be one of defined values
- last_scan_time must not be in future


## Error Handling

### Error Scenario 1: Stream Quota Exceeded

**Condition**: Attempt to create more than 15 concurrent streams
**Response**: 
- Queue the stream request
- Wait for existing stream to complete
- Log warning with current stream count
- Retry after slot becomes available

**Recovery**: 
- Automatic retry with exponential backoff
- Maximum wait time: 60 seconds
- Fallback to Stage 1 batch data if timeout

### Error Scenario 2: Tick Data Timeout

**Condition**: No tick data received for 30 seconds
**Response**:
- Log timeout warning
- Check IBKR connection status
- Cancel and restart stream
- Notify monitoring system

**Recovery**:
- Reconnect to IBKR if disconnected
- Restart stream with same parameters
- Use cached historical data as fallback
- Maximum 3 retry attempts

### Error Scenario 3: Invalid Tick Tag Data

**Condition**: Tick tag returns None or invalid value
**Response**:
- Log data quality warning
- Skip analysis for that tick
- Continue processing other ticks
- Track error rate per ticker

**Recovery**:
- Use previous valid value if available
- Mark data as incomplete in results
- Alert if error rate exceeds 10%
- No automatic retry (wait for next tick)

### Error Scenario 4: Dark Pool Calculation Error

**Condition**: RT Volume < RT Trade Volume (impossible)
**Response**:
- Log data inconsistency error
- Set dark_pool_pct to 0
- Mark result as unreliable
- Add warning to result object

**Recovery**:
- Wait for next tick update
- Validate data source
- Check for IBKR API issues
- Use historical average as fallback


### Error Scenario 5: IBKR Connection Lost

**Condition**: IBKR connection drops during active streaming
**Response**:
- Immediately stop all active streams
- Log connection loss with timestamp
- Save current state to database
- Notify all dependent modules

**Recovery**:
- Attempt reconnection with exponential backoff
- Restore streams after reconnection
- Resume from last known state
- Maximum 5 reconnection attempts

### Error Scenario 6: Memory Buffer Overflow

**Condition**: Tick data buffer exceeds memory limit
**Response**:
- Pause new stream additions
- Flush oldest data to disk
- Log memory pressure warning
- Reduce buffer size temporarily

**Recovery**:
- Process buffered data immediately
- Clear processed data from memory
- Resume normal operations
- Monitor memory usage continuously

## Testing Strategy

### Unit Testing Approach

Each module will have comprehensive unit tests covering:

1. **Module 38 (Dark Pool)**:
   - Test dark pool percentage calculation
   - Test surge detection logic (>40% and 2x average)
   - Test buy/sell pressure inference
   - Test edge cases (zero volume, negative values)
   - Mock IBKR tick data for reproducibility

2. **Module 35 (Large Orders)**:
   - Test block trade detection (>10K shares)
   - Test consecutive order tracking
   - Test institutional footprint identification
   - Test VWAP deviation calculation
   - Test time window filtering

3. **Module 36 (Liquidity)**:
   - Test volume acceleration calculation
   - Test breakout confirmation logic
   - Test exhaustion signal detection
   - Test edge cases (zero baseline, negative acceleration)

4. **Module 37 (Short Interest)**:
   - Test difficulty level tracking
   - Test squeeze score calculation
   - Test short squeeze potential detection
   - Test difficulty change detection

5. **Stream Manager**:
   - Test concurrent stream limit enforcement
   - Test stream queuing and slot management
   - Test stream lifecycle (add, remove, complete)
   - Test error handling and recovery


### Property-Based Testing Approach

**Property Test Library**: hypothesis (Python)

**Property Tests**:

1. **Stream Quota Property**:
   - Generate random stream addition/removal sequences
   - Verify concurrent count never exceeds 15
   - Verify all streams are properly tracked

2. **Dark Pool Percentage Property**:
   - Generate random volume values
   - Verify dark_pool_pct always in [0, 100]
   - Verify calculation: (rt_volume - rt_trade_volume) / rt_volume * 100

3. **Volume Monotonicity Property**:
   - Generate random volume sequences
   - Verify volume_3min ≤ volume_5min ≤ volume_10min
   - Verify cumulative nature of volumes

4. **Signal Uniqueness Property**:
   - Generate random signal sequences
   - Verify no duplicate (ticker, timestamp) pairs
   - Verify signal ordering by timestamp

5. **VWAP Pressure Property**:
   - Generate random price and VWAP values
   - Verify pressure inference consistency
   - Verify threshold logic (±0.5%)

### Integration Testing Approach

1. **End-to-End Scanner Test**:
   - Test complete two-stage scanner workflow
   - Verify Stage 1 batch screening
   - Verify Stage 2 real-time monitoring
   - Test with mock IBKR data
   - Verify results stored in database

2. **Module Integration Test**:
   - Test data flow between modules
   - Verify UnusualActivityAnalyzer integration
   - Verify TechnicalDirectionAnalyzer integration
   - Verify VolumeProfileAnalyzer integration
   - Test signal aggregation and prioritization

3. **IBKR Client Integration Test**:
   - Test tick-by-tick data streaming
   - Test generic tick tag parsing
   - Test exchange filtering (FINRA ADF)
   - Test stream management
   - Test error handling and recovery

4. **Database Integration Test**:
   - Test signal storage and retrieval
   - Test historical data queries
   - Test concurrent access
   - Test data integrity constraints


## Performance Considerations

### Concurrent Stream Management

**Challenge**: IBKR limits concurrent tick-by-tick streams to 5-15 per connection

**Solution**:
- Implement StreamManager with hard limit of 15 streams
- Use queue-based stream allocation
- Prioritize high-volume/high-gap candidates
- Automatically remove completed streams
- Monitor stream health and restart failed streams

**Performance Metrics**:
- Stream allocation time: <100ms
- Stream startup latency: <500ms
- Tick processing latency: <50ms per tick
- Memory per stream: <10MB

### Tick Data Buffering

**Challenge**: High-frequency tick data can overwhelm processing pipeline

**Solution**:
- Implement circular buffer with 10,000 tick capacity
- Process ticks in batches of 100
- Flush to disk when buffer reaches 80% capacity
- Use separate thread for disk I/O
- Implement backpressure mechanism

**Performance Metrics**:
- Buffer write time: <1ms per tick
- Batch processing time: <100ms per 100 ticks
- Disk flush time: <500ms per 10,000 ticks
- Memory usage: <100MB for all buffers

### Historical Data Caching

**Challenge**: Frequent historical data queries for baseline calculations

**Solution**:
- Cache 20-day historical averages in memory
- Update cache every 5 minutes
- Use LRU eviction policy (max 1000 tickers)
- Persist cache to disk on shutdown
- Warm cache on startup

**Performance Metrics**:
- Cache hit rate: >95%
- Cache lookup time: <1ms
- Cache update time: <10ms per ticker
- Memory usage: <50MB for 1000 tickers


### Scanner Latency Optimization

**Challenge**: Scanner must process multiple tickers with <2 second latency

**Solution**:
- Use asyncio for concurrent processing
- Parallelize Stage 1 historical data fetches
- Pipeline Stage 2 tick processing
- Implement early termination for low-priority tickers
- Use connection pooling for database access

**Performance Metrics**:
- Stage 1 screening time: <5 seconds for 50 tickers
- Stage 2 per-ticker latency: <2 seconds
- Signal generation time: <100ms
- Database write time: <50ms per signal
- Total scan cycle time: <15 seconds

### Memory Optimization

**Challenge**: Long-running scanner must maintain stable memory usage

**Solution**:
- Implement periodic garbage collection
- Clear processed tick data immediately
- Use weak references for cached data
- Limit signal history to 1000 most recent
- Monitor memory usage and alert on leaks

**Performance Metrics**:
- Baseline memory: <200MB
- Peak memory: <500MB
- Memory growth rate: <1MB per hour
- GC pause time: <10ms
- Memory leak detection: automated alerts

## Security Considerations

### API Key Protection

**Threat**: Exposure of IBKR credentials in logs or error messages

**Mitigation**:
- Store credentials in environment variables
- Never log credentials or API keys
- Use secure credential storage (e.g., AWS Secrets Manager)
- Implement credential rotation policy
- Encrypt credentials at rest

### Data Access Control

**Threat**: Unauthorized access to real-time market data

**Mitigation**:
- Implement role-based access control (RBAC)
- Require authentication for all API endpoints
- Log all data access attempts
- Implement rate limiting per user
- Use HTTPS for all network communication


### Input Validation

**Threat**: Malicious input causing system instability

**Mitigation**:
- Validate all ticker symbols against whitelist
- Sanitize all user inputs
- Implement input length limits
- Validate numeric ranges (e.g., thresholds)
- Use parameterized database queries

### Rate Limiting

**Threat**: Excessive API requests causing IBKR throttling

**Mitigation**:
- Implement request rate limiting (max 50 req/sec)
- Use exponential backoff on errors
- Monitor API usage and alert on limits
- Implement circuit breaker pattern
- Cache frequently requested data

### Data Integrity

**Threat**: Corrupted or manipulated market data

**Mitigation**:
- Validate all tick data for sanity (e.g., price > 0)
- Detect and flag anomalous data
- Implement data checksums for storage
- Log all data modifications
- Implement audit trail for critical operations

## Dependencies

### External Libraries

1. **ib_insync** (v0.9.86+)
   - Purpose: IBKR API client
   - License: BSD-2-Clause
   - Critical: Yes

2. **pandas** (v2.0.0+)
   - Purpose: Data manipulation and analysis
   - License: BSD-3-Clause
   - Critical: Yes

3. **numpy** (v1.24.0+)
   - Purpose: Numerical computations
   - License: BSD-3-Clause
   - Critical: Yes

4. **asyncio** (Python stdlib)
   - Purpose: Asynchronous I/O
   - License: PSF
   - Critical: Yes

5. **hypothesis** (v6.0.0+)
   - Purpose: Property-based testing
   - License: MPL-2.0
   - Critical: No (dev only)


### IBKR Subscription Requirements

**Current Subscriptions** (User has):
- OPRA (Options Price Reporting Authority)
- Network A/B/C (NYSE, AMEX, NASDAQ)

**Required Tick Tags** (All included in existing subscriptions):
- Tick 48 (RT Volume) - OPRA
- Tick 77 (RT Trade Volume) - OPRA
- Tick 63-65 (Short-term volume) - Network A/B/C
- Tick 46 (Shortable difficulty) - IBKR computed
- Tick 89 (Shortable shares) - IBKR computed
- Tick 411 (RT Historical Volatility) - IBKR computed
- Tick 165 (52-week high/low) - Network A/B/C
- Tick 100-101 (Call/Put volume/OI) - OPRA

**Additional Costs**: None (all features use existing subscriptions)

### System Dependencies

1. **IBKR TWS or IB Gateway**
   - Version: 10.19+ (stable API)
   - Connection: localhost:4002 (paper) or :4001 (live)
   - Required: Yes

2. **SQLite Database**
   - Version: 3.35.0+
   - Purpose: Signal storage and historical data
   - Required: Yes

3. **Python Runtime**
   - Version: 3.9+
   - Required: Yes

### Integration Points

1. **scanner_service.py**
   - Integration: Add two-stage scanner logic
   - Changes: Minimal (extend existing methods)
   - Backward compatible: Yes

2. **calculation_layer/module30_unusual_activity.py**
   - Integration: Add new signal types
   - Changes: Extend UnusualActivityAnalyzer
   - Backward compatible: Yes

3. **calculation_layer/module24_technical_direction.py**
   - Integration: Add liquidity metrics
   - Changes: Extend TechnicalDirectionAnalyzer
   - Backward compatible: Yes

4. **calculation_layer/module34_volume_profile.py**
   - Integration: Add short-term volume analysis
   - Changes: Extend VolumeProfileAnalyzer
   - Backward compatible: Yes

5. **data_layer/ibkr_client.py**
   - Integration: Add tick-by-tick methods
   - Changes: Extend IBKRClient class
   - Backward compatible: Yes


## Deployment Strategy

### Phase 1: Dark Pool Data Integration (Weeks 1-2)

**Deliverables**:
- Module 38: Dark Pool Activity Inference
- Module 35: Unusual Large Order Detection
- IBKRClientEnhanced with tick-by-tick support
- StreamManager implementation
- Unit tests for both modules

**Success Criteria**:
- Dark pool detection accuracy >70%
- Large order detection latency <2 seconds
- Stream manager enforces 15-stream limit
- All unit tests passing

**Rollout**:
- Deploy to paper trading environment
- Monitor for 3 days
- Validate against known dark pool events
- Fix any issues before Phase 2

### Phase 2: Short-Term Liquidity & Short Interest (Weeks 3-4)

**Deliverables**:
- Module 36: Short-Term Liquidity Monitor
- Module 37: Short Interest Analysis
- Integration with TechnicalDirectionAnalyzer
- Integration tests

**Success Criteria**:
- Volume acceleration detection accuracy >80%
- Short squeeze detection accuracy >75%
- Scanner latency remains <2 seconds
- All integration tests passing

**Rollout**:
- Deploy to paper trading environment
- Monitor for 5 days
- Validate against historical short squeezes
- Optimize performance if needed

### Phase 3: Advanced Enhancements (Weeks 5-6)

**Deliverables**:
- Module 18 Enhancement: Real-time HV
- Module 1 Enhancement: 52-Week High/Low
- Module 14 Enhancement: Options Flow
- Complete integration with scanner_service
- End-to-end tests

**Success Criteria**:
- IBKR data utilization reaches 80%+
- All modules integrated seamlessly
- Scanner handles 15 concurrent tickers
- All tests passing (unit, integration, e2e)

**Rollout**:
- Deploy to paper trading environment
- Monitor for 7 days
- Conduct user acceptance testing
- Deploy to live environment with monitoring


### Monitoring and Observability

**Metrics to Track**:
1. IBKR data utilization percentage (target: 80%+)
2. Concurrent stream count (max: 15)
3. Scanner latency per ticker (target: <2 seconds)
4. Dark pool detection rate (signals per hour)
5. Large order detection rate (signals per hour)
6. Short squeeze alerts (signals per day)
7. Memory usage (baseline: <200MB, peak: <500MB)
8. Error rate per module (target: <1%)
9. API request rate (target: <50 req/sec)
10. Database write latency (target: <50ms)

**Alerting Thresholds**:
- Critical: Stream count exceeds 15
- Critical: Scanner latency exceeds 5 seconds
- Warning: Memory usage exceeds 400MB
- Warning: Error rate exceeds 5%
- Warning: API request rate exceeds 40 req/sec
- Info: Dark pool surge detected (>40%)
- Info: Short squeeze potential detected

**Logging Strategy**:
- Debug: All tick data and calculations
- Info: Module signals and alerts
- Warning: Data quality issues and retries
- Error: Connection failures and exceptions
- Critical: System failures and data corruption

**Dashboard Metrics**:
- Real-time stream count visualization
- Dark pool activity heatmap
- Large order timeline
- Short interest trend chart
- Scanner performance metrics
- Error rate by module

### Rollback Plan

**Trigger Conditions**:
- Scanner latency exceeds 10 seconds consistently
- Error rate exceeds 10% for any module
- Memory leak detected (growth >10MB/hour)
- IBKR connection failures exceed 5 per hour
- Data corruption detected in database

**Rollback Steps**:
1. Disable new module features via feature flags
2. Revert to previous scanner_service version
3. Clear corrupted data from database
4. Restart IBKR connection
5. Monitor system stability for 1 hour
6. Investigate root cause
7. Fix issues and redeploy with additional tests

**Data Preservation**:
- Backup database before each deployment
- Export all signals to JSON before rollback
- Preserve logs for post-mortem analysis
- Document all issues and resolutions

## Success Metrics

### Quantitative Metrics

1. **IBKR Data Utilization**: 33% → 80%+ (target achieved)
2. **Dark Pool Detection Accuracy**: >70% (validated against known events)
3. **Scanner Latency**: <2 seconds per symbol (performance target)
4. **Concurrent Stream Management**: 5-15 streams (quota compliance)
5. **Memory Efficiency**: <500MB peak usage (resource target)
6. **Error Rate**: <1% per module (reliability target)
7. **Test Coverage**: >90% for all new modules (quality target)

### Qualitative Metrics

1. **Backward Compatibility**: No breaking changes to existing system
2. **Code Quality**: All modules follow existing patterns
3. **Documentation**: Complete API docs and usage examples
4. **User Feedback**: Positive feedback on new features
5. **Maintainability**: Code is easy to understand and extend

---

**Document Version**: 1.0  
**Last Updated**: 2026-03-06  
**Author**: Kiro AI Assistant  
**Status**: Design Complete - Ready for Implementation
