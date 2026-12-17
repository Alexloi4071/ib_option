# 報告與驗收資料位置

更新日期：2026-11-18。

使用者查閱單一股票時，主要文字報告維持在
`output/<股票代號>/report_<股票代號>_YYYYMMDD_HHMMSS.txt`。
`main.py` 的既有輸出規則沒有改動；RTH 排名流程現已補上相同位置的文字報告。

| 位置 | 用途 |
| --- | --- |
| `output/<股票代號>/report_*.txt` | 該股票的使用者文字報告 |
| `output/<股票代號>/json/`、`csv/` | 既有完整分析流程的結構化報告及快照 |
| `output/cross_ticker_rankings/*.json`、`*.md` | 排名、四策略共同決策及來源證據；多股票掃描保留合併報告 |
| `output/rth_evidence_sessions/*.json`、`*.md` | 工作階段紀錄及各產物位置 |
| `output/paper_rth/` | 原始觀測批次、跨日合併、回放標籤預覽及對帳 |
| `output/verify/` | 離線核對及驗證結果 |

單股票排名及 RTH 工作階段會自動產生 TXT，並在 JSON 的 `user_report`
或 `artifacts.user_report` 列出位置，終端也會印出 `user_report=...`。
多股票掃描使用共用 Markdown，避免把多隻股票的合併結果誤標成一隻股票。
`--dry-run` 只保存計劃，不產生已完成的股票分析 TXT。

排名流程的 TXT 現由 `output_layer/option_decision_report.py` 專用交易渲染器產生，
直接使用保存的共同模型結果，呈現交易摘要、各策略參考行使價、權利金、資金需求、
損益兩平、最大盈虧、預期損益及獲利／觸價機率。策略特徵分數與另一套 EV
只保留於共用驗收報告，避免同一合約在主報告中出現兩套未解釋的估值。
連線、覆蓋率、原始時間／來源逐列及範圍外幣別細節保留於證據檔。

TXT 使用既有共同決策及原合約 ID 核對的報價，不重新取數、不重排策略、
不改品質閘門。沒有可信最低成本或可覆核候選時清楚標示未確認；
`NO_TRADE` 仍為暫不建倉。本次 RTH 掃描沒有完整執行的技術方向、支撐阻力、
財報事件及平倉觸發條件會標示缺項，不填入其他日期舊報告的分析。

預設從排名路徑向上尋找 `output` 資料夾作為文字報告根目錄。
如果排名檔寫在其他根目錄，TXT 使用該排名檔的父目錄；亦可透過
`--user-report-dir <根目錄>` 指定。RTH 腳本會把此選項傳給同一個排名子程序。
舊證據資料不需移動或刪除。

## 本次 NVDA 報告

- 到期日：2026-12-31。
- 使用者報告：report_NVDA_20261118_004745.txt (local-only; SHA-256 `d501543178d1162da3437187dd3a4c153a492ee55b566eb96f27f6ddf8ee911f`; `output/NVDA/report_NVDA_20261118_004745.txt`)。
- 原排名：paper_20261118_004745_rth_evidence.md (local-only; SHA-256 `4fdfba52692d541c07d740814c84028a314ab01439c965ab54db00ce6b537cba`; `output/cross_ticker_rankings/paper_20261118_004745_rth_evidence.md`)。
- 工作階段：rth_option_evidence_session_20261118_004745.json (local-only; SHA-256 `4ed71655a3a65b4467c37ef1bf887257b675a03d50ff1bc02b5fb0d1f28f8bf1`; `output/rth_evidence_sessions/rth_option_evidence_session_20261118_004745.json`)。
- 補產核對：nvda_report_publication_20261118.json (local-only; SHA-256 `f33ec7192e1afcf634813348ff24c52a637c5d0a00922151c38385cda48fd87e`; `output/verify/nvda_report_publication_20261118.json`)。

檔名沿用原工作階段的香港時間 2026-11-18 00:47；資料採集在美東
2026-11-17 盤中。TXT 是從保存結果離線補產及重排呈現，沒有新行情或重新運算排名；
原排名 JSON 的 SHA-256 保持不變。172 個候選、0 個通過品質閘門、共同決策
`NO_TRADE` 均維持原值。
