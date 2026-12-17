# Design Document

## Overview

本設計文檔描述了數據集成修復項目的技術方案，解決三個關鍵問題：

1. **Finviz 數據未傳遞到 Module 13, 14** - DataFetcher 已獲取數據但未傳遞給模塊
2. **Module 20 因數據不足跳過執行** - 需要確保從 Finviz 或其他源獲取基本面數據
3. **Module 3 使用錯誤的價格** - 應使用期權理論價（Module 15）而非股票遠期價（Module 2）

設計原則：
- **最小侵入**：只修改必要的代碼，不破壞現有功能
- **數據完整性**：確保數據在各層之間正確傳遞
- **降級保護**：當數據不可用時使用合理的默認值
- **清晰標註**：在報告中明確標示數據來源

## Architecture

### 當前數據流

```
DataFetcher.get_stock_info()
    ↓ (獲取 Finviz 數據: insider_own, inst_own, etc.)
DataFetcher.get_complete_analysis_data()
    ↓ (返回 analysis_data 字典)
main.py.run_complete_analysis()
    ↓ (調用各模塊)
Module 13, 14, 20
    ✗ (未接收到 Finviz 數據)
```

### 修復後的數據流

```
DataFetcher.get_stock_info()
    ↓ (獲取 Finviz 數據: insider_own, inst_own, peg_ratio, roe, etc.)
DataFetcher.get_complete_analysis_data()
    ↓ (確保所有 Finviz 字段都在 analysis_data 中)
main.py.run_complete_analysis()
    ↓ (從 analysis_data 提取並傳遞給模塊)
Module 13, 14
    ✓ (接收並使用 Finviz 數據)
Module 20
    ✓ (接收基本面數據並執行)
Module 3
    ✓ (使用 Module 15 的期權理論價)
```

## Components and Interfaces

### Component 1: DataFetcher 數據完整性檢查

**修改文件**: `data_layer/data_fetcher.py`

**問題分析**:
- `get_stock_info()` 已經從 Finviz 獲取了 `insider_own`, `inst_own` 等字段
- 但 `get_complete_analysis_data()` 可能沒有將這些字段包含在返回的字典中

**修改方案**:
```python
def get_complete_analysis_data(self, ticker, expiration=None):
    """
    獲取完整的分析所需數據包
    """
    # ... 現有代碼 ...
    
    # 確保 Finviz 數據被包含在返回字典中
    complete_data = {
        'ticker': ticker,
        'timestamp': datetime.now(),
        'analysis_date': today_dt.strftime('%Y-%m-%d'),
        
        # 股票數據
        'current_price': current_price,
        'stock_open': stock_info['open'],
        # ... 其他現有字段 ...
        
        # ✅ 確保 Finviz 額外數據被包含
        'insider_own': stock_info.get('insider_own'),
        'inst_own': stock_info.get('inst_own'),
        'short_float': stock_info.get('short_float'),
        'avg_volume': stock_info.get('avg_volume'),
        'peg_ratio': stock_info.get('peg_ratio'),
        'roe': stock_info.get('roe'),
        'profit_margin': stock_info.get('profit_margin'),
        'debt_eq': stock_info.get('debt_eq'),
        'atr': stock_info.get('atr'),
        'rsi': stock_info.get('rsi'),
        'beta': stock_info.get('beta'),
        
        # ... 其他字段 ...
    }
    
    return complete_data
```

### Component 2: Module 13 增強（倉位分析）

**修改文件**: `main.py` (Module 13 調用部分)

**當前狀態**:
```python
# 模塊13: 倉位分析（增強版 - 包含 Finviz 數據）
position_result = position_calc.calculate(
    volume=call_volume,
    open_interest=call_open_interest,
    price_change=price_change_pct,
    calculation_date=analysis_date_str
)

result_dict = position_result.to_dict()

# ✅ 添加 Finviz 所有權結構數據
insider_own = analysis_data.get('insider_own')  # ← 這裡獲取數據
inst_own = analysis_data.get('inst_own')
# ...
```

**問題**: 代碼已經嘗試從 `analysis_data` 獲取 Finviz 數據，但如果 `analysis_data` 中沒有這些字段，則會得到 `None`

**修復方案**: 確保 `analysis_data` 包含這些字段（在 Component 1 中修復）

### Component 3: Module 14 增強（12監察崗位）

**修改文件**: `main.py` (Module 14 調用部分)

**當前狀態**:
```python
# 模塊14: 12監察崗位（增強版 - 使用 Finviz ATR/RSI）
# ✅ 優先使用 Finviz 的標準 ATR
atr_value = analysis_data.get('atr')  # ← 這裡獲取數據
# ...
rsi = analysis_data.get('rsi')
beta = analysis_data.get('beta')
```

**問題**: 同 Module 13，需要確保 `analysis_data` 包含這些字段

**修復方案**: 確保 `analysis_data` 包含這些字段（在 Component 1 中修復）

### Component 4: Module 20 基本面健康檢查

**修改文件**: `main.py` (添加 Module 20 調用)

**當前狀態**: Module 20 未在 main.py 中調用

**修復方案**:
```python
# 模塊20: 基本面健康檢查（使用 Finviz 數據）
try:
    # 從 analysis_data 獲取基本面數據
    peg_ratio = analysis_data.get('peg_ratio')
    roe = analysis_data.get('roe')
    profit_margin = analysis_data.get('profit_margin')
    debt_eq = analysis_data.get('debt_eq')
    inst_own = analysis_data.get('inst_own')
    
    # 檢查是否有足夠的數據
    available_data_count = sum([
        peg_ratio is not None,
        roe is not None,
        profit_margin is not None,
        debt_eq is not None,
        inst_own is not None
    ])
    
    if available_data_count >= 3:  # 至少需要3個指標
        fundamental_calc = FundamentalHealthCalculator()
        fundamental_result = fundamental_calc.calculate(
            ticker=ticker,
            peg_ratio=peg_ratio,
            roe=roe,
            profit_margin=profit_margin,
            debt_eq=debt_eq,
            inst_own=inst_own,
            calculation_date=analysis_date_str
        )
        
        result_dict = fundamental_result.to_dict()
        result_dict['data_source'] = 'Finviz'
        result_dict['available_metrics'] = available_data_count
        
        self.analysis_results['module20_fundamental_health'] = result_dict
        logger.info(f"✓ 模塊20完成: 基本面健康檢查 (使用 {available_data_count}/5 個指標)")
    else:
        logger.warning(f"⚠ 模塊20跳過: 數據不足 (僅 {available_data_count}/5 個指標可用)")
        self.analysis_results['module20_fundamental_health'] = {
            'status': 'skipped',
            'reason': f'數據不足 (僅 {available_data_count}/5 個指標)',
            'available_metrics': available_data_count,
            'required_metrics': 3
        }
except Exception as exc:
    logger.warning("⚠ 模塊20執行失敗: %s", exc)
```

### Component 5: Module 3 使用正確的期權理論價

**修改文件**: `main.py` (Module 3 調用部分)

**當前狀態**:
```python
# 模塊3: 套戥水位 (若有市場價格與理論價)
if call_last_price > 0 and fv_result.fair_value > 0:
    arb_calc = ArbitrageSpreadCalculator()
    arb_result = arb_calc.calculate(
        market_option_price=call_last_price,
        fair_value=fv_result.fair_value,  # ← 錯誤：使用股票遠期價
        calculation_date=analysis_date_str
    )
```

**問題**: `fv_result.fair_value` 是股票的遠期理論價，不是期權的理論價

**修復方案**:
```python
# 模塊3: 套戥水位 (使用期權理論價)
try:
    # ✅ 使用 Module 15 計算的期權理論價
    bs_results = self.analysis_results.get('module15_black_scholes')
    
    if call_last_price > 0 and bs_results:
        # 獲取 Call 期權理論價
        call_theoretical_price = bs_results['call'].get('option_price')
        
        if call_theoretical_price and call_theoretical_price > 0:
            arb_calc = ArbitrageSpreadCalculator()
            arb_result = arb_calc.calculate(
                market_option_price=call_last_price,
                fair_value=call_theoretical_price,  # ✅ 使用期權理論價
                calculation_date=analysis_date_str
            )
            
            result_dict = arb_result.to_dict()
            result_dict['note'] = '使用 Black-Scholes 期權理論價（非股票遠期價）'
            result_dict['theoretical_price_source'] = 'Module 15 (Black-Scholes)'
            
            self.analysis_results['module3_arbitrage_spread'] = result_dict
            logger.info(f"✓ 模塊3完成: 套戥水位 (使用期權理論價 ${call_theoretical_price:.2f})")
        else:
            logger.warning("⚠ 模塊3跳過: 無法獲取期權理論價")
    else:
        logger.warning("⚠ 模塊3跳過: 缺少市場價格或理論價")
except Exception as exc:
    logger.warning("⚠ 模塊3執行失敗: %s", exc)
```

**重要**: Module 3 必須在 Module 15 之後執行，因此需要調整執行順序

### Component 6: 執行順序調整

**修改文件**: `main.py`

**當前順序**:
```
Module 1-2 → Module 3 → Module 4-14 → Module 15-19
```

**問題**: Module 3 在 Module 15 之前執行，無法使用期權理論價

**修復後順序**:
```
Module 1-2 → Module 4-14 → Module 15-19 → Module 3 (重新計算) → Module 20
```

**實現方案**:
```python
# 第3步: 運行計算模塊
logger.info("\n→ 第3步: 運行計算模塊...")

# 模塊1: 支持/阻力位
# ... (保持不變)

# 模塊2: 公允值 / 遠期理論價
# ... (保持不變)

# ⚠️ 暫時跳過 Module 3，等 Module 15 完成後再計算

# 模塊4-14: 其他模塊
# ... (保持不變)

# ========== 新增模塊 (Module 15-19) ==========
# 模塊15: Black-Scholes 期權定價
# ... (保持不變)

# 模塊16-19: 其他新模塊
# ... (保持不變)

# ========== 重新計算 Module 3 (使用期權理論價) ==========
# 模塊3: 套戥水位 (使用期權理論價)
# ... (使用 Component 5 的修復方案)

# ========== Module 20: 基本面健康檢查 ==========
# 模塊20: 基本面健康檢查
# ... (使用 Component 4 的修復方案)
```

## Data Models

### Finviz 數據字段

```python
# DataFetcher.get_stock_info() 返回的 Finviz 數據
finviz_fields = {
    # 所有權結構
    'insider_own': float,      # 內部人持股 (%)
    'inst_own': float,         # 機構持股 (%)
    'short_float': float,      # 做空比例 (%)
    
    # 交易數據
    'avg_volume': int,         # 平均成交量
    'atr': float,              # 平均真實波幅
    'rsi': float,              # 相對強弱指標
    'beta': float,             # Beta 係數
    
    # 基本面數據
    'peg_ratio': float,        # PEG 比率
    'roe': float,              # 股本回報率 (%)
    'profit_margin': float,    # 淨利潤率 (%)
    'debt_eq': float,          # 負債/股本比
}
```

### Module 20 輸入數據

```python
# FundamentalHealthCalculator.calculate() 參數
{
    'ticker': str,
    'peg_ratio': float,        # 必需（至少3個）
    'roe': float,              # 必需（至少3個）
    'profit_margin': float,    # 必需（至少3個）
    'debt_eq': float,          # 必需（至少3個）
    'inst_own': float,         # 必需（至少3個）
    'calculation_date': str
}
```

### Module 3 修復後的數據流

```python
# 修復前
Module 2 → fair_value (股票遠期價) → Module 3

# 修復後
Module 15 → option_price (期權理論價) → Module 3
```

## Error Handling

### 數據缺失處理

```python
# 1. Finviz 數據缺失
if analysis_data.get('insider_own') is None:
    logger.warning("⚠ Finviz 未提供 insider_own 數據")
    # 不影響模塊執行，只是該字段不顯示

# 2. Module 20 數據不足
available_count = sum([field is not None for field in required_fields])
if available_count < 3:
    logger.warning(f"⚠ Module 20 數據不足: {available_count}/5")
    # 跳過執行，但記錄原因

# 3. Module 3 無法獲取期權理論價
if not bs_results or not call_theoretical_price:
    logger.warning("⚠ Module 3 無法獲取期權理論價，跳過執行")
    # 跳過執行，不使用錯誤的股票遠期價
```

### 降級策略

```python
# 1. Finviz 失敗時的降級
if not finviz_data:
    logger.warning("⚠ Finviz 獲取失敗，嘗試從 Yahoo Finance 獲取")
    # 從 Yahoo Finance 獲取部分數據
    # 某些字段（如 insider_own）可能不可用

# 2. Module 15 失敗時的降級
if not bs_results:
    logger.warning("⚠ Module 15 失敗，Module 3 將跳過執行")
    # Module 3 不執行，避免使用錯誤的價格

# 3. Module 20 部分數據可用
if 3 <= available_count < 5:
    logger.info(f"ℹ Module 20 使用部分數據執行 ({available_count}/5)")
    # 使用可用數據執行，但在報告中標註
```

## Testing Strategy

### 單元測試

```python
# tests/test_data_integration.py

def test_finviz_data_in_analysis_data():
    """測試 Finviz 數據是否包含在 analysis_data 中"""
    fetcher = DataFetcher()
    analysis_data = fetcher.get_complete_analysis_data('AAPL')
    
    # 驗證 Finviz 字段存在
    assert 'insider_own' in analysis_data
    assert 'inst_own' in analysis_data
    assert 'peg_ratio' in analysis_data
    # ...

def test_module20_with_sufficient_data():
    """測試 Module 20 在數據充足時執行"""
    calc = FundamentalHealthCalculator()
    result = calc.calculate(
        ticker='AAPL',
        peg_ratio=3.6,
        roe=147.0,
        profit_margin=25.3,
        debt_eq=1.5,
        inst_own=60.5
    )
    
    assert result.health_score > 0
    assert result.grade is not None

def test_module3_uses_option_price():
    """測試 Module 3 使用期權理論價"""
    # 模擬 Module 15 結果
    bs_results = {
        'call': {'option_price': 5.50},
        'put': {'option_price': 4.20}
    }
    
    # 計算套戥水位
    arb_calc = ArbitrageSpreadCalculator()
    result = arb_calc.calculate(
        market_option_price=6.00,
        fair_value=5.50  # 使用期權理論價
    )
    
    assert result.arbitrage_spread == 0.50
```

### 集成測試

```python
# tests/test_complete_workflow.py

def test_complete_analysis_with_fixes():
    """測試完整分析流程（包含所有修復）"""
    analyzer = OptionAnalyzer()
    results = analyzer.run_complete_analysis('AAPL')
    
    # 驗證 Module 13 包含 Finviz 數據
    module13 = results['module13_position_analysis']
    assert 'insider_ownership' in module13
    assert 'institutional_ownership' in module13
    
    # 驗證 Module 14 包含 Finviz 數據
    module14 = results['module14_monitoring_posts']
    assert 'rsi' in module14
    assert 'beta' in module14
    
    # 驗證 Module 20 執行
    module20 = results.get('module20_fundamental_health')
    assert module20 is not None
    if module20.get('status') != 'skipped':
        assert 'health_score' in module20
    
    # 驗證 Module 3 使用期權理論價
    module3 = results.get('module3_arbitrage_spread')
    if module3:
        assert 'theoretical_price_source' in module3
        assert module3['theoretical_price_source'] == 'Module 15 (Black-Scholes)'
```

## Implementation Notes

### 修改順序

1. **Phase 1: DataFetcher 修復**（優先級：高）
   - 修改 `get_complete_analysis_data()` 確保包含所有 Finviz 字段
   - 測試數據完整性

2. **Phase 2: Module 20 集成**（優先級：高）
   - 在 main.py 中添加 Module 20 調用
   - 實現數據充足性檢查
   - 測試執行

3. **Phase 3: Module 3 修復**（優先級：高）
   - 調整執行順序（Module 3 移到 Module 15 之後）
   - 修改 Module 3 使用期權理論價
   - 測試套戥水位計算

4. **Phase 4: 報告輸出優化**（優先級：中）
   - 更新報告生成器，展示 Finviz 數據
   - 標註數據來源
   - 測試報告格式

5. **Phase 5: 測試和驗證**（優先級：中）
   - 運行完整測試套件
   - 驗證所有修復
   - 生成測試報告

### 向後兼容性

- 所有修改不破壞現有功能
- 如果 Finviz 數據不可用，模塊仍能執行（只是缺少額外信息）
- Module 20 數據不足時跳過執行，不影響其他模塊
- Module 3 無法獲取期權理論價時跳過執行，不使用錯誤的價格

### 日誌策略

```python
# 數據獲取日誌
logger.info("✓ 從 Finviz 獲取到 insider_own: 5.2%")
logger.warning("⚠ Finviz 未提供 peg_ratio 數據")

# 模塊執行日誌
logger.info("✓ 模塊20完成: 基本面健康檢查 (使用 5/5 個指標)")
logger.warning("⚠ 模塊20跳過: 數據不足 (僅 2/5 個指標)")

# 數據來源日誌
logger.info("✓ 模塊3使用期權理論價: $5.50 (來源: Module 15)")
logger.warning("⚠ 模塊3跳過: 無法獲取期權理論價")
```

## Performance Considerations

- 修改不增加額外的 API 調用
- 數據傳遞使用引用，不複製大型數據結構
- 執行順序調整不影響總體性能

## Security Considerations

- 不涉及敏感數據處理
- 不修改 API 認證邏輯
- 不影響數據安全性

## Deployment Strategy

1. 備份現有代碼
2. 應用修改
3. 運行測試套件
4. 驗證輸出報告
5. 監控系統運行

## Monitoring and Logging

### 關鍵指標

- Finviz 數據獲取成功率
- Module 20 執行率（vs 跳過率）
- Module 3 使用正確價格的比例
- 數據完整性檢查結果

### 報告增強

```python
# 在報告中添加數據來源摘要
data_source_summary = {
    'finviz_fields_available': ['insider_own', 'inst_own', 'peg_ratio', ...],
    'finviz_fields_missing': ['short_float'],
    'module20_status': 'executed' or 'skipped',
    'module20_metrics_used': 5,
    'module3_price_source': 'Module 15 (Black-Scholes)'
}
```
