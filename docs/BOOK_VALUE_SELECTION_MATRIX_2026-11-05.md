# 期權性價比選擇方法矩陣

**更新日期：2026-11-05**  
**用途：**把 `book/` 中可轉移的判斷原則，整理成可追溯、可測試的行使價及到期日比較方法。

## 結論

書本沒有一個適用所有策略的「最佳 Delta」或「最佳 ATM」。可操作的性價比必須先通過合約及報價品質閘門，再把每個策略的入場成本／信用、損益分布、模型獲利機率、IV 相對價值、Greeks、流動性和尾部風險一起比較。書本來源只提供判斷原則，不是歷史勝率證據。

## 書本證據與系統規則

| 來源及文字位置 | 書本方法 | 系統可實作規則 | 不可直接推論 |
|---|---|---|---|
| Sinclair《Positional Option Trading》`text.txt:526-530` | 先找有實證支持的 edge，再選結構，最後控制風險 | 先判斷方向／波動率 edge，再比較 Long Call、Long Put、Short Call、Short Put；不先由 ATM 或 Delta 決定 | 書本沒有保證任何單一行使價盈利 |
| Sinclair `text.txt:570-575` | 方向性交易可用平均收益、獲利機率、廣義 Sharpe 比較不同行使價 | 每個候選保存平均／期望收益、POP、風險調整收益及資料品質；缺一項要標示缺失 | 模型 POP 不是歷史勝率，GSR 需要完整且可信的收益分布 |
| Sinclair `text.txt:4074-4088` | 到期日不能只看最高期望收益；還要看中位數收益、回撤暴露、盈利交易比例及波動率溢價 | 跨到期日排名使用多目標表，並顯示 IV/HV、Gamma、Vega、回撤和持有期 | 不能只用最高 EV 宣稱到期日最佳 |
| Sinclair `text.txt:4398-4408` | 「最佳」取決於目標；沒有單一普遍最優行使價 | 分開輸出風險調整性價比、最低成本／最高信用、最高模型 POP、最高觸及機率和使用者偏好候選 | ATM、0.30 Delta 或最高 OI 都不能單獨叫作最佳 |
| Sinclair `text.txt:4479-4484`、`:4495-4503` | GSR 要考慮完整損益分布；風險中立價內機率不同於按主觀報酬假設估出的真實價內機率 | 對候選顯示中位數、尾部分位數、最大損失及必要的風險調整指標；方向機率要公開報酬／波動率假設 | 沒有可信收益分布時不可把 GSR 當作已驗證 edge；風險中立機率不是實際機率 |
| Sinclair `text.txt:3880-3890`、`:3966-3970` | 波動率交易的行使價要比較整條 IV 曲線及相對 ATM 的 skew 溢價；最高 IV 與最高美元溢價可能落在不同行使價 | Short premium 比較 skew、IV/HV、尾部風險和執行價差；Long premium 檢查是否買到過高 IV | 高 IV 不等於可安全賣出，低權利金也不等於便宜 |
| Natenberg《Option Volatility and Pricing》`text.txt:682-697` | Break-even／POP 適合用來比較多筆交易 | 使用實際 Long 的 ask、Short 的 bid 計算每個合約的 break-even 和模型 POP，並分開觸及機率 | POP 只在模型假設下有效，不是實際勝率 |
| Natenberg `text.txt:1364-1372` | 便宜／昂貴應比較 IV 與自身歷史範圍，不只是權利金金額 | 以 IV/HV、IV Rank／Percentile、同到期日 skew 及歷史資料判斷波動率成本 | 沒有歷史 IV 就不能宣稱「IV 便宜」 |
| Natenberg `text.txt:5662-5678` | 越 OTM 成本較低、槓桿較高，但盈利機率較低；ITM 成本較高、方向性通常較強 | Long 策略同時列 OTM、ATM、ITM 候選，顯示成本、Delta、break-even 和 POP | 不應把 OTM 低成本當成高性價比的充分條件 |
| Natenberg `text.txt:5752-5782` | 活躍成交量通常有較窄價差；低 IV 偏向買權利金，高 IV 偏向賣權利金 | 先檢查 bid/ask、成交量、OI、報價時間和資料狀態，再把 IV regime 放入策略比較 | OI 或成交量只說明流動性，不能表示方向或到價機率 |
| Passarelli《Trading Options Greeks》`text.txt:1477-1487`、`:1572-1584`、`:1628-1638`、`:1656-1664` | Delta 是價格敏感度、等效正股曝險和「到期在價內機率」的粗略交易者估計；書中明確說機率說法在數學上不精確，且 Delta 隨模型輸入變動；ITM／OTM／ATM 的 Delta 大致分別高於／低於／接近 0.50 | Long／Short 分別解讀 Greeks，並把 skew、事件、持有期及報價品質加入分數；Delta 只作曝險及候選偏好欄位 | Delta 不是扣除權利金後的勝率；固定 0.30 不適合所有策略 |

## 四種單腿策略的比較欄位

### Long Call / Long Put

1. 用 ask 作為入場成本；不能用 mark／last 代替可成交成本。
2. 比較方向預測與 IV/HV、IV Rank、skew 是否支持買入權利金。
3. 同時列出 Delta／Gamma／Theta／Vega、break-even、模型 POP、觸及目標機率、最大損失和收益分位數。
4. 讓 OTM、ATM、ITM 候選同場競爭；若使用者偏好約 0.30 Delta，僅作一個可選候選標籤。

### Short Put / Short Call

1. 用 bid 作為可收信用；列出信用額、保證金／接貨資金和最大損失。
2. 先檢查 IV 溢價、skew、預期波幅覆蓋、事件、股息及提前指派。
3. Short Put 必須確認使用者願意以行使價接貨；裸 Short Call 的無限損失不能因模型分數高而成為整體首選。
4. Delta 只能作曝險和風險帶參考，不能把 0.15–0.30 寫成系統固定規則。

## 報告應分開回答的五個問題

對每個策略、每個到期日和整條行使價鏈，分別輸出：

1. 風險調整後性價比最高（需要可用的 EV／風險及報價品質）。
2. Long 最低買入成本，或 Short 最高可收信用（單純現金流，不稱為最佳）。
3. 最高模型 POP（標明未校準模型估計）。
4. 最高觸及目標機率（標明是路徑機率，不是到期盈利機率）。
5. 最接近使用者指定 Delta／moneyness 偏好的候選（偏好欄，不覆蓋主排名）。

報告還要說明「為何不是 ATM」：列出 ATM 與入選合約的成本、IV、Delta、break-even、POP、風險調整收益、價差及排除原因。只有完整掃描且 ATM 在同一規則下勝出，才可稱 ATM 是該次條件下的最佳候選。

## 目前程式對照

| 項目 | 現況 | 驗收條件 |
|---|---|---|
| OptionCandidateComparator 全鏈掃描 | 已列舉回傳的跨到期日、跨行使價合約，並分開四策略 | 每次報告列出原始合約數、有效候選數、跳過原因和到期日覆蓋 |
| 快速掃描 | 現時只作統計，未真正淘汰候選 | 加入明確硬門檻後，仍保存全鏈覆蓋及排除原因 |
| Module 22 | 仍以 ATM 上下最多 20 個及長倉 Delta 約 0.50 作啟發式評分 | 改為全鏈或明確可配置的候選範圍；不能默認 ATM |
| canonical contract | 比較器有可執行、正期望值的風險調整領先者時，已按到期日／行使價／IBKR 身分回接並提升為 canonical；無合格者才回退 Module 22 | 完成 Paper/RTH 的跨到期日身分、天數和報告同步驗收；Module 22 保留為解釋欄位 |
| 歷史勝率 | 尚無同合約入場／退出／滑點／手續費／指派標籤，`probability_calibrated=False` | 收集非重疊結果並用 purged CV／embargo 校準後才顯示實證信心 |

## 不把 0.30 Delta 寫成預設

0.30 是使用者的交易偏好，系統應提供為可選參數，例如 `preferred_abs_delta=0.30` 和容許帶寬；沒有輸入時，預設比較多個 moneyness／Delta 區間，而不是對任何策略給固定 Delta 中心。偏好候選要與主排名並列，讓使用者知道偏好與風險調整結果是否一致。

## 參考文件

- `docs/OPTION_SYSTEM_RELIABILITY_AUDIT_2026-11-05.md`
- `calculation_layer/book_rule_metadata.py`
- `calculation_layer/option_candidate_comparator.py`
- `calculation_layer/module22_optimal_strike.py`

## 2026-11-05 實作更新

比較器領先者現在按策略逐一提升到 canonical context；只有該策略有可執行、正期望值且可精確回接的領先者才會取代 Module 22。其餘策略保留自己的 Module 22 備援。若領先者包含 IBKR `conId` 或 `localSymbol`，身份不一致或同行使價回接不唯一時會 fail closed，避免把另一份調整型或不同合約報價誤當成領先者。
