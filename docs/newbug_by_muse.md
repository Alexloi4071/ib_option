# New Findings By Muse

記錄日期為 2026-12-01。

本文件記錄完成本批 WP0 離線修正及保存快照驗收後仍存在、或由新 audit 揭露的問題。它不代表任何 IBKR 交易動作；本批沒有下單、取消訂單或修改持倉。

## 已修復

1. 報告同一合約的 OI 日期來源不一致。`snapshots` 缺少欄位時，報告現在按相同 `conId`／本地合約代碼從候選 audit／ranked row 合併 OI provenance；實際來源衝突會顯示警告。未知或 unavailable 狀態不再把已有來源日期誤判成衝突。
2. 報告排名列把缺少的 OI／成交量格式化為 0。現在顯示 `未提供`，保留真實 0 與缺失的差異。
3. 保存 acceptance audit 沒有重建候選的分層 gates，導致 256 列全部被錯誤標為不一致。audit 現在使用同一 gate builder 重建後比較，真正的 gate 差異仍會失敗。
4. 停用 IBKR 的 TXT 和 Markdown 提示已統一為繁體中文。

## 未修復或需後續決定

1. **方向 gate 與獨立策略 selector 不一致。** NVDA Short Put K=115 的候選 audit 將日線偏空／Short Put 偏多標為 BLOCKER，但 `build_joint_decision(selection_scope="independent_strategies")` 仍把方向只放入 `direction_assessment`，未放入獨立策略的 `selection_blockers`。WP1 要先決定獨立策略是否維持各自診斷排名但仍顯示方向阻擋，再用測試鎖定規則。
2. **Paper collection canonical merge 過期。** `audit_option_decision_docs.py` 發現 7 個 2026-11-24 至 2026-11-25 collection 尚未合併進 `output/paper_rth/collection_20261119_all_replay_merged.json`。這是文件／證據索引同步問題，不可把舊 canonical merge 當成最新完整樣本。
3. **完整候選 audit 仍有資料限制。** NVDA 重評 256 列中 88 列缺少獨立 payoff 所需的 bid／ask、乘數、正股或其他數值，acceptance audit 因此為 PARTIAL。沒有補齊原始欄位前，不可宣稱 256 列所有 payoff 已逐列驗證。
4. **提供者真值仍未驗收。** 保存快照的 128 張合約沒有可核實的 IBKR quote condition 和 OI API 生效日期。推定 OI 日期只供流動性判斷，不能支持日間 OI 變化、Max Pain、GEX 或勝率校準。
5. **帳戶／持倉證據未納入本批分析。** K=115 assignment 資金 gate 需要 cash／margin／持倉證據。Live 測試只可以讀取並分析，不能提交訂單、賣出或修改持倉。
6. **憑證歷史仍待清理。** 工作樹目前已移除明文 key 並啟用 Supabase RLS，但 Git 歷史仍有疑似舊 key 的版本，且未取得供應商已撤銷／輪替的證明。完成前不可宣稱 secrets rotation 已驗收。
7. **跨策略 EV 必須繼續分開標示。** 排名引擎的 ensemble EV 與共同分布模型的 forecast-vol EV 是不同模型輸出。報告已補充說明，後續不能用其中一個覆蓋另一個，也不能把任一未校準機率宣稱為歷史勝率。

## 後續順序

1. 先修正方向 gate／independent strategy 的規則與測試，重跑 NVDA K=115 trace。
2. 建立新的 canonical collection merge，納入 7 個未合併批次，再重跑文件 reconciliation。
3. 針對 88 個缺 payoff 輸入的候選追查原始保存欄位，無法補回時保持 PARTIAL。
4. 在 RTH 以單一唯讀 Live client 依序分析 GOOG、NVDA、KO、META，目標到期日 2026-12-31，缺少時回退最近較早上市日期，保存每檔報告和實際到期日。
5. 完成 T-36 外部 key 撤銷／輪替與 Git 歷史清理的獨立安全工作，再進入 WP1／WP2 的其他計算與輸出重構。
