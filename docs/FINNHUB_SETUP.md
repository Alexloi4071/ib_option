# Finnhub API 設定

Finnhub 是可選的股票報價與公司資料來源。本機沒有有效 API key 時，Finnhub 相關欄位會顯示為不可用。不同資料類型使用各自的來源與降級路徑。Finviz 只作基本面補充和篩選，不是報價來源；Finnhub 失敗不代表所有資料都自動由同一個供應商替代。

## 設定本機 API key

1. 複製 `.env.example` 為 `.env`，或在現有 `.env` 加入 `FINNHUB_API_KEY`。
2. 在本機 `.env` 貼上自己從 Finnhub 帳戶取得的 API key。
3. 重啟終端或程式，讓環境設定重新載入。

PowerShell 暫時設定方式如下。此值只適用於目前終端工作階段。

```powershell
$env:FINNHUB_API_KEY = "你的 Finnhub API key"
```

請勿把實際 key 放進程式碼、報告、日誌、截圖或 Git。`.env` 由 `.gitignore` 排除，`.env.example` 只包含空白欄位和安全預設值。Finnhub 的 API 權限、速率限制和可用端點以你的帳戶方案及供應商文件為準。

## 驗證方式

系統初始化 Finnhub client 時，可能會向 Finnhub 發出 AAPL 報價驗證請求，這會使用 API 額度。驗證成功只證明該請求在當時可用，不代表所有股票、欄位或後續請求都可用。若遇到認證或限流問題，先確認 key、帳戶端點權限及供應商限制，再查看已遮蔽的錯誤訊息。

不要把完整 URL 或錯誤回應中的認證資料複製到報告或支援訊息。系統的日誌與錯誤路徑會遮蔽已知憑證，仍應避免手動輸出 API key。

## 資料使用範圍

- Finnhub 股票報價只有在來源時間和資料品質檢查通過時，才可用於相應的股票資料路徑。
- 歷史 K 線與基本面資料的來源選擇依資料類型、欄位完整度和 freshness 規則處理。
- 美國期權到期日、合約、bid/ask、IV、Greeks、成交量及 OI 以 IBKR 為唯一期權資料來源。Finnhub 不提供本系統的期權鏈替代來源。
- Finnhub 缺值不會轉成零、現價或其他推測值。報告會保留不可用狀態。

來源範圍及新鮮度政策見 [`DATA_SOURCES_AND_FRESHNESS.md`](DATA_SOURCES_AND_FRESHNESS.md)。
