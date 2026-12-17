# 輸出層使用指南

> 本指南於 2026-12-17 重寫，取代舊版 Web／Telegram 範例及其未驗證的輸出能力聲明。現行報告路徑、欄位和驗收狀態以程式碼、測試及 [文件索引](../docs/README.md) 為準。

## 目前用途

分析報告由主分析流程或跨標的排名流程產生。JSON 保存報告輸入及計算結果，TXT 面向使用者，Markdown 用於排名和驗收摘要。股票報告通常寫入 `output/<TICKER>/`，跨標的資料和 Paper 驗收放在 `output/cross_ticker_rankings/`、`output/paper_rth/` 或 `output/verify/`。

個別檔案的命名和位置見 [報告輸出索引](../docs/REPORT_OUTPUT_LAYOUT.md) 及 [輸出產物索引](../output/INDEX.md)。不要依賴舊版文件中的範例 HTML 或 Telegram 欄位，它們不是目前支援的交付介面。

## 啟動分析

先查看目前 CLI 參數和說明：

```powershell
python main.py --help
```

使用 IBKR 時，每次連線都要明確提供使用者已聲明的 `--paper` 或 `--live`。未聲明工作階段時，不得連線。Paper 範例如下：

```powershell
python main.py --ticker AAPL --paper
```

跨標的讀取可以指定到期日，也可讓系統依已上市到期日清單選取 30 至 90 個日曆日的到期日：

```powershell
python scripts/run_cross_ticker_rank_scan.py --tickers AAPL MSFT --paper
python scripts/run_cross_ticker_rank_scan.py --tickers AAPL --paper --expiration 2027-01-15
```

`--dry-run` 只產生執行計畫，不連線。Paper／Live 資料掃描是唯讀分析，不會提交、修改或取消訂單。

## 閱讀決策與品質閘門

- `NO_TRADE` 表示目前沒有通過最終推薦品質閘門的候選。應先讀取各策略的阻擋原因和缺失輸入，再判斷報告是否符合預期。
- `execution_ready` 只有在合約身份、可執行報價、風險和其他必要證據完整時才可為真。診斷分數或排序名次本身不代表候選可交易。
- 缺失值顯示為不可用或「未提供」，不以零、預設值、估算價或其他欄位代替。
- 報告一致性檢查只核對摘要與已保存結果是否相符。它不證明定價公式正確、供應商行情真實、報價條件完整，也不代表勝率已校準。
- Paper 報告是資料觀察和分析記錄，不是下單建議或交易執行確認。

完整閘門政策、來源限制及逐項驗收狀態見 [目前修復登記](../docs/FIX_LOG_WP0.md) 與 `output/verify/final-fix-v2/G-xx.log`。

## Web 介面狀態

`web not used — deferred`。Web UI 未納入本輪使用流程，M-09 延後。此指南不宣稱 Web 或 Telegram 輸出已完成、可用或通過瀏覽器與無障礙驗收。
