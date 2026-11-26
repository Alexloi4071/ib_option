# 跨標的期權排名（唯讀）

- 產生時間：2026-11-24T14:30:27.449337+00:00
- 狀態：完成
- 股票代號：n/a
- 到期日請求數：1
- 快照成功數：1
- 候選列數：256
- 顯示排名列數：256
- 排名方法：各策略內期望值（EV）與品質特徵診斷排名
- 排名範圍：只在各自策略內比較
- 行使價掃描範圍：全部已上市行使價
- 完整行使價覆蓋：1/1 個快照
- 策略比較：共同決策使用同一預測分布、共同 EV 及有限最大損失；各策略內診斷分數仍只在策略內比較。
- 可執行期望值（EV）覆蓋：0/256
- 診斷模型期望值（EV）覆蓋：182/256
- 第 42 模組波動率預測覆蓋：256/256 個候選列
- 下單提交：已停用（唯讀掃描）
- 候選報價品質閘門：所有候選均受阻 （可供複核=0，僅供診斷=256）
- 全候選宇宙的品質阻擋原因：入場報價低於內含價值：48 列, 入場報價無效或缺失：26 列, 單邊報價或報價缺失：26 列, 未能確認未平倉合約數據的新鮮度：256 列, 無法驗證報價條件：256 列, stock_and_option_model_underlying_are_different_snapshots：256 列, 買賣價差過闊：56 列

- 判讀限制：本次沒有候選通過報價品質閘門；所有排名只供診斷，不能視為可執行交易或預期盈利。

## 到期日選擇

- 模式：未知
- 日曆日範圍：n/a 至 n/a
- 已選到期日：none
- 到期日來源：未提供

## 掃描算法

- 第 1 階段：每個股票與到期日只向 IBKR 請求一次完整行使價宇宙。
- 第 2 階段：對每個合約計算策略特徵，包括方向敏感度（Delta）、隱含波動率（IV）、歷史波動率（HV）、波動率曲面、未平倉合約（OI）、成交量、價差及資金條件。
- 第 3 階段：對買權長倉、認沽長倉、買權短倉、認沽短倉分開排名；顯示列數限制不會改變各策略前三名。
- 是否使用完整候選宇宙排名：是

## IBKR 資料環境

- 市場資料：即時；正常交易時段=是
- 正股掃描前快照（向 IBKR 請求期權鏈前）：
- `NVDA`：價格=159.605；來源=IBKR 正股最新成交價；本地觀察時間=2026-11-24T14:30:32+00:00；時效=最近觀察

## 候選計算的正股價格來源

- 以下是完整候選宇宙實際採用的正股價格；它可能晚於掃描前快照，兩者不可直接視為同一時間點。
- `NVDA:2026-12-31`：候選列=256；正股與期權模型快照狀態=兩個快照價格差異超過 0.25% 256 列
  - 計算採用價格=159.885；來源=IBKR 正股買賣盤中價；觀察時間=2026-11-24T14:30:55+00:00；使用列數=160
  - 計算採用價格=159.755；來源=IBKR 正股買賣盤中價；觀察時間=2026-11-24T14:31:00+00:00；使用列數=96
  - 期權模型內含正股價=158.97000122；來源=IBKR 期權模型希臘值內含正股價；觀察時間=2026-11-24T14:30:55+00:00；使用列數=160
  - 期權模型內含正股價=158.97000122；來源=IBKR 期權模型希臘值內含正股價；觀察時間=2026-11-24T14:31:00+00:00；使用列數=96

## 排名列

1. `NVDA` `2026-12-31` `認沽長倉` 策略排名=1/64 分數=75.549 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
2. `NVDA` `2026-12-31` `買權長倉` 策略排名=1/64 分數=74.6277 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
3. `NVDA` `2026-12-31` `認沽長倉` 策略排名=2/64 分數=73.7049 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
4. `NVDA` `2026-12-31` `買權長倉` 策略排名=2/64 分數=73.2602 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
5. `NVDA` `2026-12-31` `認沽長倉` 策略排名=3/64 分數=73.1394 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
6. `NVDA` `2026-12-31` `買權長倉` 策略排名=3/64 分數=72.7318 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
7. `NVDA` `2026-12-31` `認沽長倉` 策略排名=4/64 分數=70.3215 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
8. `NVDA` `2026-12-31` `買權長倉` 策略排名=4/64 分數=69.3966 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
9. `NVDA` `2026-12-31` `買權長倉` 策略排名=5/64 分數=69.3001 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
10. `NVDA` `2026-12-31` `買權長倉` 策略排名=6/64 分數=69.2572 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
11. `NVDA` `2026-12-31` `認沽短倉` 策略排名=1/64 分數=68.2829 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
12. `NVDA` `2026-12-31` `認沽長倉` 策略排名=5/64 分數=67.5632 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
13. `NVDA` `2026-12-31` `買權長倉` 策略排名=7/64 分數=67.2131 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
14. `NVDA` `2026-12-31` `認沽長倉` 策略排名=6/64 分數=66.5224 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
15. `NVDA` `2026-12-31` `認沽短倉` 策略排名=2/64 分數=66.2925 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
16. `NVDA` `2026-12-31` `認沽長倉` 策略排名=7/64 分數=66.1011 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
17. `NVDA` `2026-12-31` `認沽短倉` 策略排名=3/64 分數=66.043 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
18. `NVDA` `2026-12-31` `認沽長倉` 策略排名=8/64 分數=65.8413 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
19. `NVDA` `2026-12-31` `認沽長倉` 策略排名=9/64 分數=65.5776 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
20. `NVDA` `2026-12-31` `買權長倉` 策略排名=8/64 分數=65.4851 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
21. `NVDA` `2026-12-31` `認沽長倉` 策略排名=10/64 分數=65.3432 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
22. `NVDA` `2026-12-31` `買權長倉` 策略排名=9/64 分數=64.544 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
23. `NVDA` `2026-12-31` `認沽短倉` 策略排名=4/64 分數=64.4007 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
24. `NVDA` `2026-12-31` `買權長倉` 策略排名=10/64 分數=64.1178 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
25. `NVDA` `2026-12-31` `認沽短倉` 策略排名=5/64 分數=63.2078 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
26. `NVDA` `2026-12-31` `買權短倉` 策略排名=1/64 分數=63.111 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
27. `NVDA` `2026-12-31` `認沽長倉` 策略排名=11/64 分數=62.2399 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
28. `NVDA` `2026-12-31` `買權短倉` 策略排名=2/64 分數=62.0721 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
29. `NVDA` `2026-12-31` `買權短倉` 策略排名=3/64 分數=61.7238 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
30. `NVDA` `2026-12-31` `買權短倉` 策略排名=4/64 分數=61.7026 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
31. `NVDA` `2026-12-31` `買權長倉` 策略排名=11/64 分數=61.2451 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
32. `NVDA` `2026-12-31` `買權長倉` 策略排名=12/64 分數=60.9933 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
33. `NVDA` `2026-12-31` `認沽長倉` 策略排名=12/64 分數=60.7599 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
34. `NVDA` `2026-12-31` `認沽長倉` 策略排名=13/64 分數=60.7036 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
35. `NVDA` `2026-12-31` `認沽長倉` 策略排名=14/64 分數=60.1921 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
36. `NVDA` `2026-12-31` `買權長倉` 策略排名=13/64 分數=59.9889 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
37. `NVDA` `2026-12-31` `買權長倉` 策略排名=14/64 分數=59.815 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
38. `NVDA` `2026-12-31` `認沽長倉` 策略排名=15/64 分數=59.2627 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
39. `NVDA` `2026-12-31` `認沽長倉` 策略排名=16/64 分數=59.2005 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
40. `NVDA` `2026-12-31` `認沽長倉` 策略排名=17/64 分數=59.1571 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
41. `NVDA` `2026-12-31` `認沽長倉` 策略排名=18/64 分數=59.1271 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
42. `NVDA` `2026-12-31` `買權長倉` 策略排名=15/64 分數=58.9429 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
43. `NVDA` `2026-12-31` `認沽長倉` 策略排名=19/64 分數=58.7814 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
44. `NVDA` `2026-12-31` `認沽長倉` 策略排名=20/64 分數=58.7716 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
45. `NVDA` `2026-12-31` `認沽長倉` 策略排名=21/64 分數=58.7629 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
46. `NVDA` `2026-12-31` `認沽長倉` 策略排名=22/64 分數=58.7543 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
47. `NVDA` `2026-12-31` `買權長倉` 策略排名=16/64 分數=58.7513 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
48. `NVDA` `2026-12-31` `認沽長倉` 策略排名=23/64 分數=58.7457 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
49. `NVDA` `2026-12-31` `認沽長倉` 策略排名=24/64 分數=58.7382 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
50. `NVDA` `2026-12-31` `認沽長倉` 策略排名=25/64 分數=58.7308 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
51. `NVDA` `2026-12-31` `認沽長倉` 策略排名=26/64 分數=58.7247 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
52. `NVDA` `2026-12-31` `認沽長倉` 策略排名=27/64 分數=58.7185 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
53. `NVDA` `2026-12-31` `認沽長倉` 策略排名=28/64 分數=58.7123 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
54. `NVDA` `2026-12-31` `認沽長倉` 策略排名=29/64 分數=58.6528 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
55. `NVDA` `2026-12-31` `認沽短倉` 策略排名=6/64 分數=58.4982 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
56. `NVDA` `2026-12-31` `認沽短倉` 策略排名=7/64 分數=58.3882 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
57. `NVDA` `2026-12-31` `買權短倉` 策略排名=5/64 分數=58.3776 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
58. `NVDA` `2026-12-31` `認沽長倉` 策略排名=30/64 分數=57.9765 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
59. `NVDA` `2026-12-31` `認沽長倉` 策略排名=31/64 分數=57.7829 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
60. `NVDA` `2026-12-31` `認沽長倉` 策略排名=32/64 分數=57.7039 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
61. `NVDA` `2026-12-31` `認沽長倉` 策略排名=33/64 分數=57.6952 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
62. `NVDA` `2026-12-31` `認沽長倉` 策略排名=34/64 分數=57.6718 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
63. `NVDA` `2026-12-31` `認沽長倉` 策略排名=35/64 分數=57.6359 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
64. `NVDA` `2026-12-31` `認沽長倉` 策略排名=36/64 分數=57.5766 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
65. `NVDA` `2026-12-31` `認沽長倉` 策略排名=37/64 分數=57.5742 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
66. `NVDA` `2026-12-31` `認沽長倉` 策略排名=38/64 分數=57.3333 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
67. `NVDA` `2026-12-31` `認沽長倉` 策略排名=39/64 分數=57.3198 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
68. `NVDA` `2026-12-31` `認沽長倉` 策略排名=40/64 分數=57.3074 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
69. `NVDA` `2026-12-31` `認沽長倉` 策略排名=41/64 分數=57.2963 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
70. `NVDA` `2026-12-31` `買權短倉` 策略排名=6/64 分數=56.8596 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
71. `NVDA` `2026-12-31` `買權長倉` 策略排名=17/64 分數=56.611 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
72. `NVDA` `2026-12-31` `認沽短倉` 策略排名=8/64 分數=56.3045 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
73. `NVDA` `2026-12-31` `買權長倉` 策略排名=18/64 分數=56.2766 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
74. `NVDA` `2026-12-31` `認沽短倉` 策略排名=9/64 分數=56.0023 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
75. `NVDA` `2026-12-31` `認沽短倉` 策略排名=10/64 分數=55.6272 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
76. `NVDA` `2026-12-31` `認沽短倉` 策略排名=11/64 分數=55.5924 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
77. `NVDA` `2026-12-31` `買權長倉` 策略排名=19/64 分數=55.423 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
78. `NVDA` `2026-12-31` `買權短倉` 策略排名=7/64 分數=55.4076 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
79. `NVDA` `2026-12-31` `認沽短倉` 策略排名=12/64 分數=55.3516 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
80. `NVDA` `2026-12-31` `認沽短倉` 策略排名=13/64 分數=55.2197 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
81. `NVDA` `2026-12-31` `買權長倉` 策略排名=20/64 分數=55.1172 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
82. `NVDA` `2026-12-31` `認沽短倉` 策略排名=14/64 分數=55.0478 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
83. `NVDA` `2026-12-31` `認沽短倉` 策略排名=15/64 分數=54.9284 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
84. `NVDA` `2026-12-31` `認沽短倉` 策略排名=16/64 分數=54.8508 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
85. `NVDA` `2026-12-31` `買權長倉` 策略排名=21/64 分數=54.7996 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
86. `NVDA` `2026-12-31` `買權長倉` 策略排名=22/64 分數=54.7507 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
87. `NVDA` `2026-12-31` `認沽短倉` 策略排名=17/64 分數=54.7338 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
88. `NVDA` `2026-12-31` `買權短倉` 策略排名=8/64 分數=54.197 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
89. `NVDA` `2026-12-31` `買權長倉` 策略排名=23/64 分數=54.134 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
90. `NVDA` `2026-12-31` `認沽短倉` 策略排名=18/64 分數=53.9634 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
91. `NVDA` `2026-12-31` `認沽短倉` 策略排名=19/64 分數=53.9084 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
92. `NVDA` `2026-12-31` `買權長倉` 策略排名=24/64 分數=53.7498 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
93. `NVDA` `2026-12-31` `認沽短倉` 策略排名=20/64 分數=53.363 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
94. `NVDA` `2026-12-31` `買權長倉` 策略排名=25/64 分數=52.9962 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
95. `NVDA` `2026-12-31` `認沽短倉` 策略排名=21/64 分數=52.8432 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
96. `NVDA` `2026-12-31` `買權長倉` 策略排名=26/64 分數=52.4361 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
97. `NVDA` `2026-12-31` `買權短倉` 策略排名=9/64 分數=52.4316 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
98. `NVDA` `2026-12-31` `認沽短倉` 策略排名=22/64 分數=52.136 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
99. `NVDA` `2026-12-31` `買權短倉` 策略排名=10/64 分數=52.0541 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
100. `NVDA` `2026-12-31` `買權長倉` 策略排名=27/64 分數=51.8291 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
101. `NVDA` `2026-12-31` `買權長倉` 策略排名=28/64 分數=50.5178 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
102. `NVDA` `2026-12-31` `認沽短倉` 策略排名=23/64 分數=50.2609 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
103. `NVDA` `2026-12-31` `認沽長倉` 策略排名=42/64 分數=50.2132 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
104. `NVDA` `2026-12-31` `買權短倉` 策略排名=11/64 分數=50.0848 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
105. `NVDA` `2026-12-31` `買權長倉` 策略排名=29/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
106. `NVDA` `2026-12-31` `買權長倉` 策略排名=30/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
107. `NVDA` `2026-12-31` `買權長倉` 策略排名=31/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
108. `NVDA` `2026-12-31` `買權長倉` 策略排名=32/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
109. `NVDA` `2026-12-31` `買權長倉` 策略排名=33/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
110. `NVDA` `2026-12-31` `買權長倉` 策略排名=34/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
111. `NVDA` `2026-12-31` `買權長倉` 策略排名=35/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
112. `NVDA` `2026-12-31` `買權長倉` 策略排名=36/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
113. `NVDA` `2026-12-31` `買權長倉` 策略排名=37/64 分數=50.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
114. `NVDA` `2026-12-31` `認沽短倉` 策略排名=24/64 分數=50.0068 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
115. `NVDA` `2026-12-31` `買權長倉` 策略排名=38/64 分數=49.7844 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
116. `NVDA` `2026-12-31` `買權長倉` 策略排名=39/64 分數=49.7573 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
117. `NVDA` `2026-12-31` `買權短倉` 策略排名=12/64 分數=49.5475 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
118. `NVDA` `2026-12-31` `買權短倉` 策略排名=13/64 分數=49.3757 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
119. `NVDA` `2026-12-31` `買權短倉` 策略排名=14/64 分數=49.0449 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
120. `NVDA` `2026-12-31` `買權長倉` 策略排名=40/64 分數=48.7771 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
121. `NVDA` `2026-12-31` `買權短倉` 策略排名=15/64 分數=48.7474 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
122. `NVDA` `2026-12-31` `認沽長倉` 策略排名=43/64 分數=48.6339 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
123. `NVDA` `2026-12-31` `買權短倉` 策略排名=16/64 分數=48.6079 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
124. `NVDA` `2026-12-31` `認沽長倉` 策略排名=44/64 分數=48.54 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
125. `NVDA` `2026-12-31` `認沽長倉` 策略排名=45/64 分數=48.54 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
126. `NVDA` `2026-12-31` `買權長倉` 策略排名=41/64 分數=48.5171 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
127. `NVDA` `2026-12-31` `買權短倉` 策略排名=17/64 分數=48.5154 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
128. `NVDA` `2026-12-31` `買權短倉` 策略排名=18/64 分數=47.6779 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
129. `NVDA` `2026-12-31` `認沽長倉` 策略排名=46/64 分數=47.4488 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
130. `NVDA` `2026-12-31` `認沽短倉` 策略排名=25/64 分數=47.4011 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
131. `NVDA` `2026-12-31` `買權短倉` 策略排名=19/64 分數=47.34 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
132. `NVDA` `2026-12-31` `買權短倉` 策略排名=20/64 分數=47.34 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
133. `NVDA` `2026-12-31` `買權短倉` 策略排名=21/64 分數=47.34 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
134. `NVDA` `2026-12-31` `買權短倉` 策略排名=22/64 分數=47.34 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
135. `NVDA` `2026-12-31` `買權短倉` 策略排名=23/64 分數=47.1158 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
136. `NVDA` `2026-12-31` `買權短倉` 策略排名=24/64 分數=47.1021 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
137. `NVDA` `2026-12-31` `買權長倉` 策略排名=42/64 分數=46.6796 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
138. `NVDA` `2026-12-31` `買權短倉` 策略排名=25/64 分數=46.1826 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
139. `NVDA` `2026-12-31` `買權短倉` 策略排名=26/64 分數=46.1411 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
140. `NVDA` `2026-12-31` `買權短倉` 策略排名=27/64 分數=46.0669 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
141. `NVDA` `2026-12-31` `買權長倉` 策略排名=43/64 分數=46.0318 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
142. `NVDA` `2026-12-31` `買權長倉` 策略排名=44/64 分數=46.0096 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
143. `NVDA` `2026-12-31` `買權長倉` 策略排名=45/64 分數=45.9948 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
144. `NVDA` `2026-12-31` `認沽長倉` 策略排名=47/64 分數=45.9635 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
145. `NVDA` `2026-12-31` `認沽長倉` 策略排名=48/64 分數=45.94 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
146. `NVDA` `2026-12-31` `買權短倉` 策略排名=28/64 分數=45.9367 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
147. `NVDA` `2026-12-31` `認沽短倉` 策略排名=26/64 分數=45.8978 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
148. `NVDA` `2026-12-31` `買權短倉` 策略排名=29/64 分數=45.8432 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
149. `NVDA` `2026-12-31` `買權短倉` 策略排名=30/64 分數=45.4362 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
150. `NVDA` `2026-12-31` `買權短倉` 策略排名=31/64 分數=45.3031 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
151. `NVDA` `2026-12-31` `買權短倉` 策略排名=32/64 分數=45.0825 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
152. `NVDA` `2026-12-31` `買權長倉` 策略排名=46/64 分數=44.993 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
153. `NVDA` `2026-12-31` `買權短倉` 策略排名=33/64 分數=44.9044 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
154. `NVDA` `2026-12-31` `買權短倉` 策略排名=34/64 分數=44.8738 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
155. `NVDA` `2026-12-31` `買權短倉` 策略排名=35/64 分數=44.7218 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
156. `NVDA` `2026-12-31` `買權短倉` 策略排名=36/64 分數=44.568 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
157. `NVDA` `2026-12-31` `買權短倉` 策略排名=37/64 分數=44.4318 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
158. `NVDA` `2026-12-31` `買權短倉` 策略排名=38/64 分數=44.351 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
159. `NVDA` `2026-12-31` `認沽短倉` 策略排名=27/64 分數=44.3336 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
160. `NVDA` `2026-12-31` `買權短倉` 策略排名=39/64 分數=44.14 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
161. `NVDA` `2026-12-31` `買權短倉` 策略排名=40/64 分數=44.14 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
162. `NVDA` `2026-12-31` `買權短倉` 策略排名=41/64 分數=44.09 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
163. `NVDA` `2026-12-31` `買權長倉` 策略排名=47/64 分數=44.0052 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
164. `NVDA` `2026-12-31` `買權短倉` 策略排名=42/64 分數=43.8849 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
165. `NVDA` `2026-12-31` `買權短倉` 策略排名=43/64 分數=43.7549 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
166. `NVDA` `2026-12-31` `認沽短倉` 策略排名=28/64 分數=43.6059 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
167. `NVDA` `2026-12-31` `買權短倉` 策略排名=44/64 分數=43.6032 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
168. `NVDA` `2026-12-31` `認沽短倉` 策略排名=29/64 分數=43.3197 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
169. `NVDA` `2026-12-31` `認沽短倉` 策略排名=30/64 分數=43.0921 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
170. `NVDA` `2026-12-31` `買權長倉` 策略排名=48/64 分數=42.9518 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
171. `NVDA` `2026-12-31` `買權短倉` 策略排名=45/64 分數=42.9171 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
172. `NVDA` `2026-12-31` `買權長倉` 策略排名=49/64 分數=42.8503 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
173. `NVDA` `2026-12-31` `認沽長倉` 策略排名=49/64 分數=42.69 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
174. `NVDA` `2026-12-31` `買權短倉` 策略排名=46/64 分數=42.4831 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
175. `NVDA` `2026-12-31` `買權短倉` 策略排名=47/64 分數=42.1413 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
176. `NVDA` `2026-12-31` `買權短倉` 策略排名=48/64 分數=41.7542 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
177. `NVDA` `2026-12-31` `買權長倉` 策略排名=50/64 分數=41.2797 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
178. `NVDA` `2026-12-31` `認沽短倉` 策略排名=31/64 分數=41.16 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
179. `NVDA` `2026-12-31` `買權長倉` 策略排名=51/64 分數=41.1471 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
180. `NVDA` `2026-12-31` `認沽短倉` 策略排名=32/64 分數=40.9527 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
181. `NVDA` `2026-12-31` `認沽短倉` 策略排名=33/64 分數=40.9063 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
182. `NVDA` `2026-12-31` `買權短倉` 策略排名=49/64 分數=40.84 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
183. `NVDA` `2026-12-31` `認沽短倉` 策略排名=34/64 分數=40.7566 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
184. `NVDA` `2026-12-31` `認沽短倉` 策略排名=35/64 分數=40.4751 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
185. `NVDA` `2026-12-31` `買權短倉` 策略排名=50/64 分數=40.1591 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
186. `NVDA` `2026-12-31` `買權短倉` 策略排名=51/64 分數=40.0712 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
187. `NVDA` `2026-12-31` `買權短倉` 策略排名=52/64 分數=39.8069 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
188. `NVDA` `2026-12-31` `認沽短倉` 策略排名=36/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
189. `NVDA` `2026-12-31` `認沽短倉` 策略排名=37/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
190. `NVDA` `2026-12-31` `認沽短倉` 策略排名=38/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
191. `NVDA` `2026-12-31` `認沽短倉` 策略排名=39/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
192. `NVDA` `2026-12-31` `認沽短倉` 策略排名=40/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
193. `NVDA` `2026-12-31` `認沽短倉` 策略排名=41/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
194. `NVDA` `2026-12-31` `認沽短倉` 策略排名=42/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
195. `NVDA` `2026-12-31` `認沽短倉` 策略排名=43/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
196. `NVDA` `2026-12-31` `認沽短倉` 策略排名=44/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
197. `NVDA` `2026-12-31` `認沽短倉` 策略排名=45/64 分數=39.74 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
198. `NVDA` `2026-12-31` `認沽短倉` 策略排名=46/64 分數=39.6371 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
199. `NVDA` `2026-12-31` `認沽短倉` 策略排名=47/64 分數=39.5413 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
200. `NVDA` `2026-12-31` `認沽短倉` 策略排名=48/64 分數=39.4224 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
201. `NVDA` `2026-12-31` `認沽短倉` 策略排名=49/64 分數=39.1235 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
202. `NVDA` `2026-12-31` `認沽短倉` 策略排名=50/64 分數=38.5818 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
203. `NVDA` `2026-12-31` `買權短倉` 策略排名=53/64 分數=38.5818 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
204. `NVDA` `2026-12-31` `認沽短倉` 策略排名=51/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
205. `NVDA` `2026-12-31` `認沽短倉` 策略排名=52/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
206. `NVDA` `2026-12-31` `認沽短倉` 策略排名=53/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
207. `NVDA` `2026-12-31` `買權短倉` 策略排名=54/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
208. `NVDA` `2026-12-31` `認沽短倉` 策略排名=54/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
209. `NVDA` `2026-12-31` `認沽短倉` 策略排名=55/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
210. `NVDA` `2026-12-31` `認沽短倉` 策略排名=56/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
211. `NVDA` `2026-12-31` `認沽短倉` 策略排名=57/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
212. `NVDA` `2026-12-31` `認沽短倉` 策略排名=58/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
213. `NVDA` `2026-12-31` `認沽短倉` 策略排名=59/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
214. `NVDA` `2026-12-31` `認沽短倉` 策略排名=60/64 分數=38.24 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
215. `NVDA` `2026-12-31` `買權長倉` 策略排名=52/64 分數=38.1983 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
216. `NVDA` `2026-12-31` `買權短倉` 策略排名=55/64 分數=36.9171 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價低於內含價值
217. `NVDA` `2026-12-31` `認沽長倉` 策略排名=50/64 分數=36.6988 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
218. `NVDA` `2026-12-31` `認沽長倉` 策略排名=51/64 分數=36.1636 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
219. `NVDA` `2026-12-31` `買權長倉` 策略排名=53/64 分數=35.1661 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
220. `NVDA` `2026-12-31` `買權長倉` 策略排名=54/64 分數=34.686 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
221. `NVDA` `2026-12-31` `買權長倉` 策略排名=55/64 分數=34.4178 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
222. `NVDA` `2026-12-31` `認沽短倉` 策略排名=61/64 分數=34.39 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
223. `NVDA` `2026-12-31` `認沽長倉` 策略排名=52/64 分數=34.2253 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
224. `NVDA` `2026-12-31` `買權長倉` 策略排名=56/64 分數=34.1222 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
225. `NVDA` `2026-12-31` `買權長倉` 策略排名=57/64 分數=33.3991 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
226. `NVDA` `2026-12-31` `買權長倉` 策略排名=58/64 分數=33.1923 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
227. `NVDA` `2026-12-31` `買權長倉` 策略排名=59/64 分數=32.9728 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
228. `NVDA` `2026-12-31` `認沽長倉` 策略排名=53/64 分數=32.6288 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
229. `NVDA` `2026-12-31` `買權長倉` 策略排名=60/64 分數=32.0491 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
230. `NVDA` `2026-12-31` `買權長倉` 策略排名=61/64 分數=31.5007 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
231. `NVDA` `2026-12-31` `買權長倉` 策略排名=62/64 分數=31.3179 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
232. `NVDA` `2026-12-31` `買權長倉` 策略排名=63/64 分數=31.1667 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
233. `NVDA` `2026-12-31` `認沽短倉` 策略排名=62/64 分數=31.14 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
234. `NVDA` `2026-12-31` `認沽長倉` 策略排名=54/64 分數=30.733 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
235. `NVDA` `2026-12-31` `買權短倉` 策略排名=56/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
236. `NVDA` `2026-12-31` `買權短倉` 策略排名=57/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
237. `NVDA` `2026-12-31` `買權短倉` 策略排名=58/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
238. `NVDA` `2026-12-31` `買權短倉` 策略排名=59/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
239. `NVDA` `2026-12-31` `買權短倉` 策略排名=60/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
240. `NVDA` `2026-12-31` `買權短倉` 策略排名=61/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
241. `NVDA` `2026-12-31` `買權短倉` 策略排名=62/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
242. `NVDA` `2026-12-31` `買權短倉` 策略排名=63/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
243. `NVDA` `2026-12-31` `買權短倉` 策略排名=64/64 分數=30.04 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
244. `NVDA` `2026-12-31` `認沽長倉` 策略排名=55/64 分數=29.3443 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
245. `NVDA` `2026-12-31` `買權長倉` 策略排名=64/64 分數=29.3434 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
246. `NVDA` `2026-12-31` `認沽短倉` 策略排名=63/64 分數=28.54 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
247. `NVDA` `2026-12-31` `認沽短倉` 策略排名=64/64 分數=28.54 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=單邊報價或報價缺失,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots,入場報價無效或缺失
248. `NVDA` `2026-12-31` `認沽長倉` 策略排名=56/64 分數=25.1134 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
249. `NVDA` `2026-12-31` `認沽長倉` 策略排名=57/64 分數=23.826 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
250. `NVDA` `2026-12-31` `認沽長倉` 策略排名=58/64 分數=23.2668 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
251. `NVDA` `2026-12-31` `認沽長倉` 策略排名=59/64 分數=22.9731 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
252. `NVDA` `2026-12-31` `認沽長倉` 策略排名=60/64 分數=21.6717 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
253. `NVDA` `2026-12-31` `認沽長倉` 策略排名=61/64 分數=19.1053 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
254. `NVDA` `2026-12-31` `認沽長倉` 策略排名=62/64 分數=19.0624 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
255. `NVDA` `2026-12-31` `認沽長倉` 策略排名=63/64 分數=18.4971 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots
256. `NVDA` `2026-12-31` `認沽長倉` 策略排名=64/64 分數=18.2218 資料來源=IBKR 快照 資格=僅供診斷 說明=不可視為交易建議 執行阻擋原因=買賣價差過闊,無法驗證報價條件,未能確認未平倉合約數據的新鮮度,stock_and_option_model_underlying_are_different_snapshots

## 各策略排行榜（分開計分）

- `買權長倉`：候選列=64；可複核=0；僅供診斷=64；最高分=74.6277；最高分標的=NVDA 2026-12-31
  - 第 1 名：`NVDA` `2026-12-31` 行使價=165.0 方向敏感度（Delta）=0.47702911496162415 分數=74.6277 預期值（EV）=69.25 成本=1015.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 第 2 名：`NVDA` `2026-12-31` 行使價=155.0 方向敏感度（Delta）=0.6051663756370544 分數=73.2602 預期值（EV）=166.64 成本=1530.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 第 3 名：`NVDA` `2026-12-31` 行使價=160.0 方向敏感度（Delta）=0.5414891242980957 分數=72.7318 預期值（EV）=107.75 成本=1260.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 最低成本：不可用（沒有候選具備有效雙邊入場報價及有效價格檢查）
- `認沽長倉`：候選列=64；可複核=0；僅供診斷=64；最高分=75.549；最高分標的=NVDA 2026-12-31
  - 第 1 名：`NVDA` `2026-12-31` 行使價=160.0 方向敏感度（Delta）=-0.4610100984573364 分數=75.549 預期值（EV）=101.96 成本=1220.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 第 2 名：`NVDA` `2026-12-31` 行使價=165.0 方向敏感度（Delta）=-0.5261377692222595 分數=73.7049 預期值（EV）=163.86 成本=1515.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 第 3 名：`NVDA` `2026-12-31` 行使價=170.0 方向敏感度（Delta）=-0.5907388925552368 分數=73.1394 預期值（EV）=217.97 成本=1860.0 成本基準=買入權利金成本 權利金收入=未提供 資格=僅供診斷
  - 最低成本：不可用（沒有候選具備有效雙邊入場報價及有效價格檢查）
- `買權短倉`：候選列=64；可複核=0；僅供診斷=64；最高分=63.111；最高分標的=NVDA 2026-12-31
  - 第 1 名：`NVDA` `2026-12-31` 行使價=200.0 方向敏感度（Delta）=0.12474328279495239 分數=63.111 預期值（EV）=33.23 成本=15988.5 成本基準=備兌持股或保證金需求 權利金收入=159.0000033378601 資格=僅供診斷
  - 第 2 名：`NVDA` `2026-12-31` 行使價=190.0 方向敏感度（Delta）=0.18952390551567078 分數=62.0721 預期值（EV）=55.31 成本=15988.5 成本基準=備兌持股或保證金需求 權利金收入=276.99999809265137 資格=僅供診斷
  - 第 3 名：`NVDA` `2026-12-31` 行使價=185.0 方向敏感度（Delta）=0.2337084263563156 分數=61.7238 預期值（EV）=80.79 成本=15988.5 成本基準=備兌持股或保證金需求 權利金收入=370.0000047683716 資格=僅供診斷
  - 最低成本：不可用（沒有候選具備有效雙邊入場報價及有效價格檢查）
- `認沽短倉`：候選列=64；可複核=0；僅供診斷=64；最高分=68.2829；最高分標的=NVDA 2026-12-31
  - 第 1 名：`NVDA` `2026-12-31` 行使價=125.0 方向敏感度（Delta）=-0.12383126467466354 分數=68.2829 預期值（EV）=154.89 成本=12500.0 成本基準=指派所需資金 權利金收入=236.9999885559082 資格=僅供診斷
  - 第 2 名：`NVDA` `2026-12-31` 行使價=130.0 方向敏感度（Delta）=-0.15599386394023895 分數=66.2925 預期值（EV）=167.62 成本=13000.0 成本基準=指派所需資金 權利金收入=300.0 資格=僅供診斷
  - 第 3 名：`NVDA` `2026-12-31` 行使價=120.0 方向敏感度（Delta）=-0.09862073510885239 分數=66.043 預期值（EV）=138.18 成本=12000.0 成本基準=指派所需資金 權利金收入=187.00000047683716 資格=僅供診斷
  - 最低成本：不可用（沒有候選具備有效雙邊入場報價及有效價格檢查）

## 四策略獨立分析

- `NVDA:2026-12-31`：共同狀態=可用；共同動作=不交易；可執行候選=0；共同排序依據=各策略特徵排名與共用分布損益（未扣成本）；機率已校準=否
  - 四策略各自排名，沒有跨策略優勝者；技術方向只作各策略適合度背景。
  - 買權長倉：可執行=0；診斷候選=行使價=165.0；EV/張=-92.56；到期獲利機率=27.48%；阻擋=共同模型預期損益不為正：64, 報價或指派執行條件未通過：64
  - 認沽長倉：可執行=0；診斷候選=行使價=160.0；EV/張=-71.71；到期獲利機率=36.37%；阻擋=共同模型預期損益不為正：64, 報價或指派執行條件未通過：64
  - 買權短倉：可執行=0；診斷候選=行使價=200.0；EV/張=-3.24；到期獲利機率=91.66%；阻擋=共同模型預期損益不為正：8, 報價或指派執行條件未通過：36, 報價無效或單位衝突：19, 損益或到期時間輸入無效：9, 裸賣看漲損失無上限，不能使用有限風險回報率排序：36
  - 認沽短倉：可執行=0；診斷候選=行使價=125.0；EV/張=138.63；到期獲利機率=91.77%；阻擋=共同模型預期損益不為正：6, 報價或指派執行條件未通過：31, 報價無效或單位衝突：29, 損益或到期時間輸入無效：4
  - 限制：四策略分別分析及排名；不合併 Long Call 與 Short Put，也不產生跨策略優勝者。
  - 限制：方向判斷目前只使用日線價格技術資料；公司新聞／消息情緒尚未接入共同決策。
  - 限制：機率與預期損益未經樣本外校準；未扣佣金、融資、稅項和持股現金股息。
  - 限制：回報率是各自持有至到期的回報，不是年化回報；跨期限風險不同。
  - 限制：備兌看漲按現價計入持股資本與到期股價損益；提前指派仍由獨立風險閘門處理。

## 候選覆蓋範圍

- 涵蓋股票數：1
- `NVDA`：256 個候選；到期日=2026-12-31；策略分布=買權長倉：64 列, 買權短倉：64 列, 認沽長倉：64 列, 認沽短倉：64 列

## 各股票與到期日的行情資料品質

- `NVDA:2026-12-31`：行情類型=即時；希臘值覆蓋率=100.0%；隱含波動率（IV）覆蓋率=100.0%；雙邊報價=115；流動性資料=108
  - 證據覆蓋：未平倉合約數值=128/128；未平倉合約日期=0/128；報價條件=0/128；交易所來源=128/128
  - 本地降級計算：IV=0；Greeks=0；失敗=0

## 第 42 模組波動率預測（各股票與到期日）

- `NVDA:2026-12-31`：狀態=可用；預測波動率=56.11%；資料來源=日線成交資料與期權鏈隱含波幅
