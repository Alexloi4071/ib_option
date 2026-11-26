# 問題定位與修改方案

日期：2026-04-07

## 1. 本次定位基準

我先用目前程式碼直接跑了和「前一輪修復項」最相關的回歸測試：

```powershell
pytest -q tests\test_pipeline_audit_fixes.py `
  tests\test_provider_degradation_governance.py `
  tests\test_module31_advanced_metrics.py `
  tests\test_report_summary_consistency.py `
  tests\test_ibkr_connection_target.py `
  tests\test_local_observed_iv_history.py `
  tests\test_dividend_aware_iv.py
```

結果：

- `10 failed`
- `25 passed`
- `1 warning`

結論很明確：目前不是單一 bug，而是「幾個已知問題只有部分修到，外加一些 refactor regression」混在一起。

## 2. 已確認的問題

### 問題 A：介面回歸，原本測試依賴的方法被拿掉了

現象：

- `tests/test_pipeline_audit_fixes.py::test_option_chain_expiration_guard_rejects_mismatch`
  - `DataFetcher` 缺少 `_finalize_option_chain_result`
- `tests/test_pipeline_audit_fixes.py::test_prepare_analysis_data_reuses_prefetched_payload_without_refetch`
  - `OptionsAnalysisSystem` 缺少 `_prepare_analysis_data`

定位：

- `data_layer/data_fetcher.py` 目前找不到 `_finalize_option_chain_result`
- `main.py` 目前找不到 `_prepare_analysis_data`
- `main.py` 直接走 `self.fetcher.get_complete_analysis_data(ticker, expiration)`

根因判斷：

- 前一輪重構把「到期日校驗 / prefetch reuse」邏輯改成直接串在主流程裡，但沒有保留相容 wrapper。
- 測試仍以舊的 helper contract 驗證，因此現在屬於 regression，不是測試寫錯。

修改方案：

1. 在 `data_layer/data_fetcher.py` 補回 `_finalize_option_chain_result(...)`，做成薄封裝。
2. 這個方法至少要負責：
   - 驗證 option chain 實際 expiration 是否與請求 expiration 一致
   - 不一致時回傳 `(None, error_message)`
   - 一致時回傳 `(normalized_result, None)`
3. 在 `main.py` 補回 `_prepare_analysis_data(...)`，做成主流程前置封裝。
4. 這個方法至少要負責：
   - 若有 `prefetched_analysis_data`，直接重用，不重新 fetch
   - 驗證 `expiration` / `normalized_selected_expirations`
   - 保持與目前 `run_complete_analysis` 的資料格式一致

優先級：`P0`

---

### 問題 B：Summary 仲裁邏輯沒有完成，仍然只相信最上層 `strategy_recommendations`

現象：

- `tests/test_report_summary_consistency.py::test_report_consistency_warns_when_observe_summary_ignores_directional_trade_candidate`
  - 期待 `WARN`，實際拿到 `PASS`
- `tests/test_report_summary_consistency.py::test_summary_arbitration_promotes_executable_directional_trade_candidate`
  - 期待 `Long Put`，實際還是 `Observe / Wait`
- `tests/test_report_summary_consistency.py::test_summary_observe_wait_explicitly_states_directional_blocker`
  - 期待 blocker 原因寫進 `strategy_reason`，實際沒有
- `tests/test_report_summary_consistency.py::test_summary_requires_executable_strike_before_trade_ready`
  - 沒有 executable strike 仍回傳 `TRADE`

定位：

- `output_layer/report_generator.py:791`
  - `_build_report_summary(...)`
- `output_layer/report_generator.py:990`
  - `_get_recommended_strategy(...)`
- `output_layer/report_generator.py:1105`
  - `_get_trade_recommendation(...)`
- `output_layer/report_generator.py:824`
  - `_evaluate_report_consistency(...)`

根因判斷：

- `_get_recommended_strategy(...)` 目前只要 `strategy_recommendations` 有值，就直接用第一筆，沒有再和 Module 24 / 22 / 26 做交叉仲裁。
- `_get_trade_recommendation(...)` 沒有把「是否有可執行 strike」「Module 26 是否真的 BUY」當作硬條件。
- `_evaluate_report_consistency(...)` 只檢查：
  - summary strategy 是否等於 top strategy
  - observe/wait 是否沒下 strike
  - 是否誤塞 fake IV Rank
- 但它沒有檢查：
  - Module 24 是否已有高信心方向
  - Module 22 是否已有可執行候選 strike
  - Module 26 是否是 `BUY` 還是 `HOLD`

修改方案：

1. 在 `report_generator.py` 增加一層 summary arbitration helper，例如：
   - `_resolve_summary_strategy(...)`
   - `_resolve_directional_candidate(...)`
2. 仲裁規則建議改成：
   - 若 `strategy_recommendations[0]` 是 `Observe / Wait`
   - 但 Module 24 有高信心方向
   - 且 Module 22 有對應策略的 top recommendation
   - 且 Module 26 action = `BUY`
   - 則 summary 應升級為對應方向策略，例如 `Long Put`
3. 若 Module 24 / 22 指向可交易，但 Module 26 不是 `BUY`：
   - summary 可維持 `Observe / Wait`
   - 但 `strategy_reason` 必須明確寫 blocker，例如 `Module 26 action is HOLD, not BUY`
4. `trade_recommendation` 必須新增硬閘：
   - 沒有 executable strike => `NO_TRADE`
   - observe/wait => `NO_TRADE`
   - provider/data quality critical => `NO_TRADE`
5. `consistency_checks` 必須新增 warn 規則：
   - summary 忽略 directional executable candidate
   - summary 維持 wait 但沒有寫 blocker

優先級：`P0`

---

### 問題 C：provider degradation 有資料，但沒有真正接進 summary 決策

現象：

- `tests/test_provider_degradation_governance.py::test_summary_downgrades_confidence_when_provider_quality_is_critical`
  - `_build_report_summary()` 不接受 `api_status`
  - 測試直接報 `TypeError`

定位：

- `output_layer/report_generator.py:791`
  - `_build_report_summary(self, raw_data, calculation_results)` 只收兩個參數
- `output_layer/report_generator.py:271`
  - `_generate_json_report(..., api_status=None)` 已經拿到了 `api_status`
  - 但呼叫 summary 時仍是 `self._build_report_summary(raw_data or {}, calculation_results)`

根因判斷：

- 系統其實已經有 `api_status` / `fallback_used` / `health_score` 機制。
- 但 summary builder 沒有把這批資料接進來。
- 所以資料品質治理只停留在 report 其他區塊，沒有進到最重要的 trade-facing decision。

修改方案：

1. 將 `_build_report_summary(...)` 改成接受 `api_status=None`
2. `_generate_json_report(...)`、`_format_decision_summary(...)` 呼叫 summary 時都把 `api_status` 傳入
3. 在 summary 中新增欄位：
   - `data_quality_status`
   - `data_quality_reasons`
4. 建議治理規則：
   - `health_score.score < 60` 或 option chain 使用 fallback => `critical`
   - `critical` 時將 `direction_confidence` 至少降到 `Low`
   - `trade_recommendation` 直接降為 `NO_TRADE`
5. 讓 summary 文案直接說明：
   - 哪個資料面退化
   - 為什麼這次不能給 trade-ready 結論

優先級：`P0`

---

### 問題 D：報表 formatter 沒有把已存在的 provenance / proxy 資訊完整輸出

現象：

- `tests/test_report_summary_consistency.py::test_module18_formatter_calls_out_proxy_mode`
  - 期待顯示 `Proxy Source: yfinance_historical_price_hv30_proxy`
  - 目前沒有
- `tests/test_report_summary_consistency.py::test_module24_formatter_shows_split_candle_sources`
  - 期待同時顯示
    - `Daily Source: Yahoo Finance`
    - `Intraday Source: Finnhub`
  - 目前只有一行 `Data Source`
- `tests/test_report_summary_consistency.py::test_module27_formatter_displays_dual_day_counts`
  - `T/C` 會顯示
  - 但表格標題沒有清楚的 `Expiration`

定位：

- `output_layer/report_generator.py:1596`
  - `_format_module18_historical_volatility(...)`
- `output_layer/report_generator.py:4015`
  - `_format_module24_technical_direction(...)`
- `output_layer/report_generator.py:4327`
  - `_format_module27_multi_expiry_comparison(...)`

根因判斷：

- Module 18 formatter 只顯示 error / detail，沒有把 `iv_rank_details.mode`、`proxy_source` 顯式輸出。
- Module 24 formatter 只讀 `data_source`，沒有拆開 `daily_data_source` / `intraday_data_source`。
- Module 27 formatter 雖然內容有日數與評分，但表頭可讀性不足，屬於輸出契約不完整。

修改方案：

1. Module 18 formatter：
   - 如果 `iv_rank_details.mode == 'hv_proxy'`
   - 明確輸出：
     - `Historical IV Mode: hv_proxy`
     - `Proxy Source: yfinance_historical_price_hv30_proxy`
     - `IV Rank unsupported in proxy mode`
2. Module 24 formatter：
   - 優先輸出
     - `Daily Source: ...`
     - `Intraday Source: ...`
   - 若兩者都存在，再補總結 `Data Source: Mixed: ...`
3. Module 27 formatter：
   - 表格 header 改成穩定、可測試、可讀的純文字欄位
   - 至少包含：
     - `Expiration`
     - `T/C Days`
     - `Premium`
     - `IV`
     - `Theta`
     - `Score`

優先級：`P1`

---

### 問題 E：IBKR 連線 resolver 已修，但 CLI/help/startup message 仍是舊埠號

現象：

- `tests/test_ibkr_connection_target.py` 是通過的
  - 代表 `resolve_ibkr_connection_target()` 本身已正確回傳 `4002/4001`
- 但 `main.py` 仍然寫死：
  - `--live` help 顯示 `7496`
  - `--paper` help 顯示 `7497`
  - startup log 也仍印 `7496/7497`

定位：

- `data_layer/ibkr_client.py:233`
  - `resolve_ibkr_connection_target(...)` 已正確
- `main.py:4868`
  - CLI help 仍寫死 `7496`
- `main.py:4870`
  - CLI help 仍寫死 `7497`
- `main.py:4956`
  - startup log 仍寫死 `7496`
- `main.py:4961`
  - startup log 仍寫死 `7497`

根因判斷：

- 連線解析層已更新為 Gateway 預設埠，但 CLI 文案與 logger 還是舊的 TWS 文案。
- 這會導致使用者看到的資訊和實際行為不一致。

修改方案：

1. `main.py` 不要再硬編碼埠號
2. CLI help / startup banner 改成使用同一套 resolver 或共享常數
3. 文案格式建議直接顯示：
   - `Paper Trading via IB Gateway (127.0.0.1:4002)`
   - `Live Trading via IB Gateway (127.0.0.1:4001)`
4. 若使用者手動覆蓋 port，則顯示實際 resolved target

優先級：`P1`

---

### 問題 F：仍有編碼與輸出噪音，但目前不是主阻塞

現象：

- `help.txt`、部分舊 md、以及部分 formatter 輸出仍出現亂碼或混合字元
- 測試也已經開始要求 formatter 輸出更穩定的固定字串

根因判斷：

- 專案同時混用了舊版 Big5/CP950 內容、Unicode box drawing、和後續 UTF-8 修補。
- Windows console / log / 檔案輸出的契約沒有完全統一。

修改方案：

1. 先不要全專案大清洗，避免無關 churn
2. 先修和 regression 直接相關的 formatter 與 help 文案
3. 後續再做一輪「輸出穩定化」：
   - formatter 用穩定 UTF-8 或純 ASCII
   - help / log / report 關鍵欄位避免依賴易亂碼符號

優先級：`P2`

## 3. 已確認不是目前主問題，或已部分修好

以下幾塊在本次 focused regression 中是通過的，不應再當成主 blocker：

- `tests/test_dividend_aware_iv.py`
  - 股息調整後的 IV 計算是正常的
- `tests/test_local_observed_iv_history.py`
  - `DataFetcher.get_historical_iv()` 已能優先讀取本地觀測到的 ATM IV 歷史
- `tests/test_module31_advanced_metrics.py`
  - OI alias normalization、Max Pain / GEX unavailable handling、避免假 `0.0` 已基本到位
- `tests/test_ibkr_connection_target.py`
  - IBKR 連線 target resolver 本身是對的

補充判斷：

- `data_layer/data_fetcher.py` 已有 `hv_proxy` 與 `local_observed_iv` 兩種 historical IV mode
- 代表 P0-01 並不是完全沒做，而是「資料治理/summary/formatter 還沒全接完」

## 4. 建議修復順序

### 第一批：先解決會讓回歸測試直接紅燈的 P0

1. 補回 `_finalize_option_chain_result`
2. 補回 `_prepare_analysis_data`
3. 重做 summary arbitration
4. 把 `api_status` 接進 `_build_report_summary`
5. 加上 trade gating：沒有 strike / quality critical / module26 非 BUY 時禁止 `TRADE`

### 第二批：補齊輸出契約

1. Module 18 formatter 顯示 proxy mode 與 proxy source
2. Module 24 formatter 顯示 daily/intraday split source
3. Module 27 formatter header 改成穩定文字欄位

### 第三批：清理非主阻塞但會誤導使用者的項目

1. `main.py` 的 IBKR CLI/help/startup 埠號文案
2. 與關鍵報表相關的編碼噪音

## 5. 驗收標準

### 最低驗收

下列測試必須全綠：

```powershell
pytest -q tests\test_pipeline_audit_fixes.py `
  tests\test_provider_degradation_governance.py `
  tests\test_report_summary_consistency.py `
  tests\test_ibkr_connection_target.py
```

### 建議完整驗收

```powershell
pytest -q tests\test_pipeline_audit_fixes.py `
  tests\test_provider_degradation_governance.py `
  tests\test_module31_advanced_metrics.py `
  tests\test_report_summary_consistency.py `
  tests\test_ibkr_connection_target.py `
  tests\test_local_observed_iv_history.py `
  tests\test_dividend_aware_iv.py
```

### 預期修復完成後的結果

- summary 不再靜默忽略 directional trade candidate
- provider/data quality 差時，summary 會自動降級，不再給假性 trade-ready 結論
- formatter 會把 proxy/source/provenance 明確寫出來
- CLI/help/startup 顯示的 IBKR host/port/mode 與實際連線一致
- 舊 helper contract 恢復，回歸測試不再因方法消失而失敗

## 6. 一句話總結

現在最大的問題不是單點算法，而是「主流程重構後，summary 決策層、舊 helper contract、以及輸出契約沒有一起補齊」，所以修復應該先回到契約一致性，而不是再往下加新功能。
