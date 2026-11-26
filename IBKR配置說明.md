# IBKR 與市場資料設定

> 本文件於 2026-11-05 依現行程式和資料政策更新。舊版「Yahoo Finance 是期權鏈備援」及舊版預設連接埠說明已失效。

## IBKR 訂閱和資料範圍

- **OPRA**：美國上市股票／ETF期權的 L1 報價來源。系統從 IBKR 取得到期日、合約、bid/ask、成交量、未平倉量、IV 和可用的模型 Greeks。
- **Network A/B/C**：正股／ETF L1 行情，依 CTA Network A、CTA Network B 和 Nasdaq UTP 的上市／報價覆蓋提供 underlying 數據；它們不取代 OPRA。
- 指數期權還需要其 underlying 指數本身適用的市場數據權限。
- 訂閱名稱不保證 API 回傳每個診斷欄位。現有 IBKR API 探測未能取得部分期權報價條件和 OI 供應商 as-of 時間；報告會將其標為未知或要求覆核。
- Live、Frozen、Delayed、Delayed Frozen 會分開記錄。延遲或凍結數據只能作診斷，不能通過即時執行品質閘門。

## 系統資料政策

- 美國上市期權鏈和期權報價只使用 IBKR。IBKR 不可用時，系統不會改用 Yahoo/yfinance、Finnhub 或 Alpha Vantage 期權鏈填補。
- 股票歷史 K 線及部分較慢變化資料可使用已配置的外部來源作備援；來源、時間和備援狀態應隨報告保存。技術指標由 K 線本地計算。
- Yahoo Finance 的 `yfinance` 是非官方客戶端，可能受限流或封鎖；只作股票歷史資料／基本面備援，不是 OPRA 期權報價授權。
- 若期權來源缺失、報價延遲、合約身分不全或市場品質證據不足，報告應顯示 `NO_TRADE`、診斷結果或要求覆核，不可把 reference-only 報價寫成可執行價格。
- 機率欄目前是未校準模型估計，不是歷史勝率。資料來源或書籍規則本身不會增加機率信心。

## 連接設定

專案目前讀取下列環境變數；`.env.example` 的 Gateway 範例連接埠為 Paper `4002`、Live `4001`。若你的 TWS/Gateway 使用不同連接埠，請以實際 API 設定為準。

```env
IBKR_ENABLED=False
IBKR_HOST=127.0.0.1
IBKR_PORT_PAPER=4002
IBKR_PORT_LIVE=4001
IBKR_CLIENT_ID=100
```

`IBKR_ENABLED=False` 是一般設定預設值；`main.py --paper` 會選取 Paper Gateway，`main.py --live` 會選取 Live Gateway，`--use-ibkr` 會要求使用 IBKR。請勿同時以多個分析程序重複擷取相同鏈；不同 Client ID 不會增加行情精度或加速單一分析。

Paper 分析範例：

```powershell
python main.py --ticker AAPL --paper
```

## 查看報告是否使用到合格數據

檢查報告的 `market_data_provenance`、`data_fetch_ledger`、`quote_quality`、`contract_identity` 和 `execution_gate`。`PASS` 只代表該檢查項目通過：公式稽核的 `PASS` 可證明保存後的算術、合約鍵和來源列一致，不能證明供應商原始報價正確、數據同步或預測機率有效。

## 官方參考

- IBKR 市場資料訂閱與交易所覆蓋：[Market Data Subscriptions](https://www.interactivebrokers.com/en/pricing/market-data-pricing.php)
- IBKR TWS API：[TWS API Documentation](https://www.interactivebrokers.com/campus/ibkr-api-page/twsapi-doc/)
- IBKR API 市場資料政策與系統限制：[Data Sources and Freshness](docs/DATA_SOURCES_AND_FRESHNESS.md)
- 目前工程驗收狀態：[Option System Reliability Audit](docs/OPTION_SYSTEM_RELIABILITY_AUDIT_2026-11-05.md)
