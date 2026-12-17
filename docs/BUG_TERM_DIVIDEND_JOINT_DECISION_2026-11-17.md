# BUG 跟進：行情訂閱、期限利率、股息與四策略共同決策

> Historical analysis and acceptance record. Apply later G-task records for current
> OI, direction, quote-quality, and recommendation policy. Counts below refer to
> the saved samples and are not current market-data coverage or win-rate evidence.

更新日期：2026-11-17（香港／澳門時間）。本文件接續 `P1C_OFFLINE_AUDIT_2026-11-17.md`；該文件的原始稽核數字屬歷史證據，不應刪除。本批完成首批程式整合、盤外重播及一次 Paper 欄位探測，並未完成跨日 RTH 驗收或勝率校準。

## 追加 RTH 修補結果（2026-11-17 23:32–23:34 香港／澳門時間）

本次使用一個 Paper Gateway client，AAPL、到期日 `2026-12-18`，唯讀、沒有下單或 what-if。產物如下：

- 排名：`output/cross_ticker_rankings/paper_20261117_233234_rth_evidence.json` 及同名 `.md`
- 工作階段：`output/rth_evidence_sessions/rth_option_evidence_session_20261117_233234.json` 及同名 `.md`
- 原始觀察：`output/paper_rth/collection_20261117_233234_rth_evidence.json`
- 對帳：`output/paper_rth/reconciliation_20261117_233234_rth_evidence.json`
- 算術稽核：`output/verify/rth_repair_audit_20261117_233234.json`
- 來源／單位稽核：`output/verify/saved_option_data_audit_20261117_233234.json`

結果為 Live type 1、RTH=true；204 張合約（102 Call、102 Put）、408 個四策略列、顯示排名 12 列。品質探測、帳戶證據、標籤預覽和文件對帳均在同一排名連線內完成；對帳為 2,900 筆觀察、0 個重覆分析 ID、0 個已標籤樣本。最後一次算術稽核檢查 52 個成本／損益欄位並通過，單一正股監察訂閱檢查亦通過。帳戶探測本次為可用，但不等於候選已通過交易風險審批。

本次修正 `run_rth_option_evidence_session.py` 的生命週期分類：排名子程序返回碼 2 時，包裝器會先讀排名 JSON 的 `status`。若排名產物是 `completed`，即使內嵌帳戶或資料證據受阻，也會標示為「排名完成但證據／風險受阻」，並繼續唯讀品質、標籤預覽及對帳；只有排名產物本身是 `blocked`、不可讀或程式／連線失敗，才會停止後續階段。這避免把帳戶風險閘門誤報成排名或連線失敗。

排名報告新增正股價格 lineage：分開列出向 IBKR 請求鏈前的正股快照，以及完整候選列實際採用的逐合約正股買賣盤中價和 IBKR 期權模型內含正股價、來源、觀察時間及列數。這次掃描前快照約為 353.90（15:32:38 UTC），候選計算值在 353.79–353.93（15:32:42–15:32:56 UTC），模型內含正股價約 354.0974；它們是不同觀察時間／欄位，報告不再把它們混成單一「現價」。

品質閘門仍然沒有放寬：可執行 EV 覆蓋為 0/408、可複核候選為 0；204/204 合約仍缺提供者 OI as-of、quote condition 和交收股數證據，交易所來源亦未能核實。因此四策略排名仍是診斷排序，不能稱為交易建議、實證勝率或已驗證的最大性價比。來源稽核狀態是 `numeric_lineage_pass_with_limitations`，不是 provider price truth 或所有公式已驗證。

## 本次下一階段進度（2026-11-17）

已修正 `DataFetcher.get_dividend_calendar()` 的歷史日期旁路：

- 不再把最後一筆歷史派息日期加 90 日當作下一次除息日。
- Finnhub 只有歷史事件時不再退回最後一筆歷史資料；回傳 `historical_only`，除息日期和單次金額保持未知。
- Yahoo `dividendRate` 只保存為年化股息率，不能冒充下一次派息金額；未來除息日期和事件金額分開保存。
- 日曆結果加入事件狀態、來源、單次金額、年化股息率及是否發行人確認，完整資料包同步保存這些欄位。

新增 `tests/test_dividend_calendar.py`，覆蓋歷史 Yahoo 日期、Finnhub 歷史-only 回應、最近未來事件選擇和年化股息率單位。相關回歸測試共 191 項通過。

報告層現在把 `provider_reported_next` 顯示為「供應商報告，未經確認」，並保留來源；只有 `issuer_confirmed` 才會標成發行人已確認。新增報告 provenance 測試；此前完整套件為 **915 passed、1 skipped、5 warnings**，本次加入狀態分類、lineage 和證據覆蓋報告後已再跑完整套件 **920 passed、1 skipped、5 warnings**。

本次仍未宣稱完整未來派息表已確認。IBKR generic tick 456 只提供供應商的下一次事件；沒有事件時仍是未知，不等於零股息。美式期權定價只把有明確日期和金額的事件送入離散股息輸入。

## 第二階段：資料證據覆蓋報告（2026-11-18）

排名報告的行情品質段落已增加逐到期日的證據覆蓋率：未平倉合約數值、未平倉合約來源日期、報價條件、交易所來源分開列出「已提供／總合約」，並另列本地 IV／Greeks 降級計算和失敗數。這些欄位只描述證據覆蓋，不會把缺失欄位改成可執行資料，也不會放寬品質閘門。

對 IBKR 標準 `reqMktData`／`ib_insync.Ticker` 的現有實作檢查結論如下：

- Call／Put OI 會分別使用 `callOpenInterest`／`putOpenInterest`；本次可取得的是數值，不包含提供者 as-of 日期。下載時間只保存為本地觀察時間，不能冒充 OI 日期。
- `quoteCondition`、`quote_condition` 等欄位在本次標準期權快照沒有提供；`AllLast.specialConditions` 是成交條件，不可當成 bid／ask 報價條件。
- `bidExchange`／`askExchange`／`lastExchange` 的映射已存在；本次供應商回傳為空，所以交易所來源是不可用，不是程式漏取。SMART 合約路由也不會被冒充成實際報價交易所。
- 因此目前沒有證據需要追加 OPRA 或 Network A/B/C 同類訂閱；若要放行這三類證據，需找到能以相同合約 ID 和明確 as-of／quote-condition 定義提供資料的互補來源，並先做對帳，不會直接混入排名。

本階段新增的報告覆蓋測試和 IBKR 欄位回歸目前聚焦套件為 **96 passed、1 warning**；完整套件會在本階段最後一次回歸後更新數字。

## OI／quote condition 的資料決策更新

OPRA 和 Network A/B/C 已足以支持本次測試中 IBKR 的個股期權／正股 Level 1 欄位；Paper 探測也收到 Call／Put 分開的 OI 數值。這些訂閱不會自動增加標準 `reqMktData` 的 OI as-of 日期或 OPRA quote-condition 欄位，故目前不需要盲目追加相同訂閱。

已保存的互補來源審查顯示：Cboe DataShop Option Quote Intervals 可提供 NBBO、交易所和可選 OI／Greeks，但屬另外購買的延遲或歷史資料；Massive／Polygon 的歷史 quote 端點可帶 exchange 和 SIP timestamp，但即時／完整期權權限依方案而定。它們尚未取得使用者授權或與 IBKR 合約 ID 對接，因此不會被當作自動放行來源。ThetaData 亦需另行訂閱和授權。沒有合格互補源前，品質閘門繼續要求 OI 日期和 quote condition，診斷模型與可執行建議保持分開。

## 下一步順序

1. 盤外完成剩餘非 OI／quote-condition 阻擋的分類抽查，逐列核對 bid／ask、價差、內在價、交易所、合約交收和正股／模型觀察時間；本次 204 張合約的基本算術與身份稽核已先完成。
2. 一個 Paper client 在另一交易日 RTH 重複驗收一隻股票、一個到期日及有限合約；保存 OI right、行情時間、利率／股息 lineage 和四策略同一份摘要。上一批已完成單日 AAPL 證據，但不取代跨日結果。
3. 小樣本通過後才掃描預設 30–90 日的到期日及行使價；不在盤外用負一報價產生推薦。
4. 跨多日保存相同合約的入場／退出標籤，完成時間隔離、樣本外驗證和機率校準後，才可把模型機率稱為經驗勝率。

## 工程目的

讓使用者輸入美股代號和到期日後，能比較看漲買入、看跌買入、賣出看漲及賣出看跌的進場價格、資金需求、最大損失、模型預期損益、到期獲利機率和期間觸價機率。最低成本、最高機率、最大可能利潤是不同目標，不應合併成沒有定義的「性價比」。目前共同排序明確採用「共同模型預期損益／有限最大損失」，同時保留成本與機率分項。

未指定到期日的正式分析仍須掃描 30–90 個日曆日內所有掛牌到期日及上市行使價；當日或少於 30 日的到期日只接受明確指定。書本提供的邏輯、策略條件和數學關係可轉成規則，不能替代行情證據或讓模型機率自動變成已校準勝率。

## 訂閱是否不足

目前沒有證據需要為本系統追加付費行情訂閱。OPRA 和 Network A/B/C 一般已涵蓋美國個股期權及正股 Level 1 報價；實際權限還要看同一帳戶及 API/Paper 的回傳結果。本次探測沒有出現訂閱拒絕代碼，但盤外樣本不能證明所有合約的 RTH 報價品質。

| 所需資料 | 現有能力／本次證據 | 解法與訂閱判斷 |
|---|---|---|
| 個股期權報價、IV、Greeks | OPRA；Paper 樣本兩張期權為 type 1，收到模型 IV | 盤中核實 bid/ask、時間及合約；目前無加購依據 |
| 正股 Level 1 | Network A/B/C；AAPL Paper 樣本有有效雙邊報價 | 重用正股監察訂閱；不是要求市場深度 |
| 未平倉合約數值 | generic tick 101；樣本收到 Call OI 5,988、Put OI 4,662 | 數值可取得，仍須區分缺值、零值和來源日期 |
| OI 的來源日期 | 標準 Ticker 沒有對應 as-of 欄位 | 取得有明確合約和來源日期的互補樣本；不能用下載時間冒充 |
| OPRA 報價條件 | 此標準行情介面未提供系統要求的條件欄位 | 先確認其他介面／供應源的實際欄位；加買相同介面訂閱不會自動補欄位 |
| 到期期限利率 | 免費 FRED Treasury CMT 曲線可連線 | 本批已整合；不需 IBKR 額外行情訂閱 |
| 完整未來派息表 | IBKR 下一次日期／金額不是完整公司公告表 | 分清 provider 預期、公司已確認及歷史資料；完整公告來源仍待整合 |

OI 每日更新的數值、行情接收時間及來源 as-of 是三件事。成交 `AllLast.specialConditions` 也不是報價條件。現有品質政策要求來源證據，因此「0 候選通過」既有 API 能力原因，也有報價本身不合格的原因，不能全歸因於訂閱或演算法。

官方資料核對：

- [IBKR tick 類型](https://interactivebrokers.github.io/tws-api/tick_types.html)：OI generic 101；股息 generic 456／回傳 tick 59。
- [IBKR option computations](https://interactivebrokers.github.io/tws-api/option_computations.html)：即時 Greeks 需要期權和相關正股行情權限。
- [IBKR 行情訂閱表](https://www.interactivebrokers.com/en/pricing/research-news-marketdata.php)。
- [IBKR 市場資料介面](https://interactivebrokers.github.io/tws-api/md_request.html)。
- [FRED DGS1MO](https://fred.stlouisfed.org/series/DGS1MO)、[FRED DGS3MO](https://fred.stlouisfed.org/series/DGS3MO)。

成功取得的文字證據在 `output/verify/source_review_20261117/`。IBKR Campus 曾回傳 403，Treasury 官網方法頁逾時；本批不把這些失敗請求當成已讀證據。

## 已修復與實作

| 編號 | 問題 | 本批處理 | 狀態 |
|---|---|---|---|
| B-20261117-06 | 期權沿用 10 年期利率與無聲 5% fallback | 新增期限曲線；IV／Greeks／定價主鏈路使用配對的連續利率，保留日期及轉換依據；缺失時不生成本地定價 | 程式及數值驗證完成；非完整零息曲線 |
| B-20261117-07 | 下一次或歷史派息被延伸成季度時間表 | 移除正式來源及無人呼叫的舊投射路徑；只使用有日期／金額／來源的事件 | 首批完成；完整公司公告來源未完成 |
| B-20261117-08 | 四策略分數不可比；所有 Short Call 被排除共同選擇 | 新增共同分布與共同損益摘要，接入比較器、掃描器及報告；備兌按正股加 call 計算，裸賣無有限風險排名 | 基準整合完成；仍須實盤時段與成本／帳戶驗收 |
| B-20261117-09 | 額外到期日可能沿用其他迴圈的剩餘年期 | 每個到期日獨立使用交易所收市時間的 ACT/365 | 已修復 |
| B-20261117-10 | 跨夏令時間用牆鐘差，遺漏一小時 | 到期和除息期限先轉 UTC 計算實際秒數 | 已修復，含 DST 數值測試 |
| B-20261117-11 | 比較器內在價可能沿用掃描開始股價 | 已有每合約正股監察值時使用該值；與共同比較基準差異過大時阻擋 | 已修復，保留兩個基準的來源 |
| B-20261117-12 | 共同排名每列重建到期日日曆 | 改為每股票／到期日只計算一次；1,204 列只有 4 組期限計算 | 已修復；完整保存快照重播 2.102 秒 |
| B-20261117-13 | 舊報告備兌風險覆寫共同總倉位風險 | 有共同決策時沿用共同合約、現價持股資本、風險和到期日；一致性檢查驗證該決策來源 | 已修復，含完整摘要測試 |
| B-20261117-14 | 把 margin_available 當成接貨現金 | Short Put 不再把可用保證金等同現金備兌資金 | 已修復 |

### 利率適用性與單位

一次取得 1M、3M、6M、1Y、2Y、5Y、10Y 曲線；每份分析共用原始下載，逐到期日配對。上下期限必須來自同一來源日期，不混日；未來日期、過期觀測或缺少配對期限會返回不可用。來源觀測超過 7 個日曆日不進本地定價；磁碟快取不會把下載日期變成 as-of。

以 log discount factor 插值：6M 以下採聲明清楚的簡單 investment-yield ACT/365 代理；1Y 以上採半年複利 par-yield 代理，最後轉為連續利率。少於首期限時只使用首期限連續利率至今日的平坦代理。這是可追溯的國債期限代理，**不是 bootstrapped 零息／OIS 曲線，也不是券商融資成本**。高精度折現和資金成本驗收仍屬後續工作。

原 `get_risk_free_rate()` 的 10 年期百分點欄位保留給宏觀／估值用途；期權使用獨立 `option_pricing_rate.rate_decimal`。使用者明確輸入 `4.5` 才轉為 `0.045` 一次；零利率有效，不用 truthiness 改成預設值。使用者來源沒有市場觀測日，不假造日期。

本次真實免費來源驗證：2026/12/18 約 4.1029%、2027/02/19 約 4.3019%，來源觀測日都是 2026-11-13。這些數字是保存驗證時點的期限結果，非目前即時報價。一次下載、另一次呼叫為快取命中；見 `live_treasury_rate_verification.json`。

### 股息適用性

- 下一次 provider 事件標記 `provider_reported_next`，不提升成 issuer confirmed。
- 只使用估值後、到期前的有效事件；同一事件去重；同日金額衝突時不進公式。
- 除息日當天的現價已反映除息，不再重扣同日股息。期限使用美東日期和 UTC 實際秒數。
- 有離散現金股息時，美式定價器以離散事件處理，不另扣同一個連續股息率。只剩年股息率時標為連續收益率代理；沒有事件也沒有收益率時標為未知、僅診斷用零假設。
- 空事件表不代表已確認零股息；下一次事件也不證明未來派息表完整。超過下一次除息的遠期合約尤其需補充公司公告。

本次 Paper 只收到一筆 2027-02-08、每股 0.27 的下一次事件。它不在 2026/12/18 合約期間；不能把這筆事件延伸成 2026 年其餘季度的派息，也不能因此聲稱完整派息表已確認。

### 共同決策的定義及界限

同一股票和到期日的四策略使用相同波動率和同一個零預期股價回報 lognormal 基準分布。主分析使用有明確單位的 HV；保存快照掃描使用該股票／期限的共用 forecast。不同 strike 的 IV 仍可用作各合約診斷，不能讓每個策略自行創造一個偏向自己的股價分布。

共同 EV、獲利機率與觸價機率使用封閉形式計算。技術方向只篩選方向，不把「高信心」轉為未校準的漂移。Long 以 ask、Short 以 bid；模型價格和成交 last 不能替代入場雙邊行情。

備兌總倉位每股到期損益為 `min(S_T,K)-S_0+credit`；以現價作為持股機會成本。最大損失為 `(S_0-credit)×交收股數`，資本需求列出持股市值，不把收到權利金當成零風險資金。非標準交收要核對；裸 call 損失無上限，不偽造有限風險回報率。Short Put 的接貨現金與保證金分開。未知持股、交收、指派資料或資金權限仍需覆核。

此共同 EV 未扣佣金、額外滑價、融資和持股現金股息；跨期限比較不是年化回報或相同持有期的優劣證明。選到的是明確假設下的模型偏好，不是「最大利潤而且最大勝率」的保證。完整出售股份意願、持股佔用、退出及資金機會成本仍須繼續整合。

## Paper 實際欄位探測

時間：2026-11-17 18:52 香港／澳門時間，盤外。只使用一個 Paper client，唯讀連接，總時限 25 秒；一條正股和兩條期權 stream。取消 streams 後斷線；沒有委託、what-if 或長駐背景連線。

- AAPL stock type 1，bid 352.61／ask 353.50，屬保存時點樣本。
- 2026/12/18、355 Call/Put 合約 ID 927346994／927347053，type 1；兩邊都收到模型 IV 約 0.23795。
- Call 的 callOpenInterest 5,988；Put 的 putOpenInterest 4,662。不能誤取另一個 right 的零值。
- 期權 bid/ask 為 -1，是盤外缺少有效報價，不能拿來產生可執行推薦。
- 沒有訂閱拒絕；記錄的 2104／2107／2119／2158 為資料服務連線狀態訊息。
- 重複讀取股息事件各一次，沒有新增 market-data request ID，也沒有新增 client。
- 標準 Ticker 仍沒有 OI as-of 和報價條件。

歷史探測來源現位於 `tools/manual_probes/probe_paper_capabilities.py`。此版本要求明確聲明 session mode，輸出檔名包含 mode 和 UTC 時間戳；歷史結果仍按本批原始記錄解讀。需要新證據時才應手動執行。

## 驗證與保存證據

此前完整套件：**909 passed、1 skipped、6 warnings，105.95 秒**；本次修復後最後一次完整執行為 **920 passed、1 skipped、5 warnings，135.24 秒**。跳過的是需要明確啟用的完整 live Paper integration smoke test；本批另外執行了上述有時限的真實 Paper 欄位探測，不能把兩者混稱完整 RTH 分析驗收。完整套件輸出由本次命令即時取得，證據覆蓋及 IBKR 欄位聚焦回歸 96 通過。並已完成修改檔案 `py_compile` 與 `git diff --check`。

- 數值測試包括百分點轉換、獨立折現公式、不同期限、同日配對、過期／未來來源、下載重用、股息去重／衝突、DST、美式模型 fallback。
- 共同決策測試包括 put-call payoff 關係、獨立 ATM 封閉公式、同分布對 strike IV 的不變性、備兌總倉位與資本、裸 call 無限風險、觸價／ITM／獲利區分、方向篩選及完整報告合約一致性。
- 最終離線重播在 `output/verify/term_dividend_joint_20261117_final/`；耗時紀錄 `timing.json` 為 2.102 秒。
- 原始來源 SHA-256：`c75f13bd4d483a8e95b2dfd0e67770a8cbc9a69cc3e5007d570f5cd7250830a2`，原始快照未修改。
- 仍有 602 張合約、1,204 策略列、0 列通過原品質閘門；375 列只欠 OI／quote-condition 證據，829 列另有其他阻擋。共同決策沒有為了產生 winner 而放寬閘門。
- 四個到期日的共同模型均可計算，但沒有執行條件完整通過的勝出者。此處 0 是通過數，不是 0% 勝率。

## 未完成及後續次序

1. **盤外，資料能力／政策：** 對 OI 日期和報價條件取得具合約 ID、日期、欄位定義及權限的真實樣本；目前沒有驗證過的免費替代源可保證同時滿足全部條件。不先買不明確的套裝，也不以時間猜測補欄位。若確定普通 API 不支援，正式保留「模型候選／需覆核」能力與受阻的自動推薦，清楚列出兩者界限。
2. **盤外，計算適用性：** 公司公告股息的完整期間、經紀商資金成本／零息曲線、佣金／滑價、備兌持股現金股息、持股可用量與出售意願；逐項接入同一共同摘要。以獨立公式與邊界案例驗證，避免新增第二套相互矛盾決策。
3. **盤外，資料引用：** 逐類抽查原快照另有問題的 829 列，核對 quote side、負值、來源交易所、adjusted deliverable、內在價和正股／模型時間差；每個來源只取一次，所有重播用保存資料。
4. **RTH，先小樣本再擴大：** 一個 Paper client，先 1 隻股票、1 個到期日及有限合約；驗證正股＋期權有效雙邊價格、合約身份、OI 取對 right、來源時間、rate/dividend lineage 和共同報告。通過後再跑預設 30–90 日全部到期及行使價；資料品質不合格就記原因，不反覆盲掃。
5. **跨日 RTH，結果驗證：** 保存相同合約後續報價與明確退出規則，建立可審查標籤，再做時間隔離、樣本外驗證及校準。未達條件前，報告只能稱模型估計，不能宣稱歷史勝率已驗證。

本批狀態用交付及證據列示；不沿用早先缺乏共同分母的工程百分比，也不把單元測試全通過等同工程或交易結果 100% 可信。

## 跨交易日同一合約回放乾跑（2026-11-18）

使用現有合併資料 `output/paper_rth/collection_20261117_all_replay_merged.json` 執行唯讀標籤預覽，沒有修改原始快照、沒有提交委託，也沒有把診斷資料改成成交資料。結果為 2,900 筆觀測、0 個有效報價回放標籤；這是品質證據不足的阻止結果，不是勝率為 0%。

阻擋原因統計如下：

| 原因 | 筆數 |
|---|---:|
| execution_blocked | 1,430 |
| outside_rth_unverified | 666 |
| quote_condition_unverified | 482 |
| one_sided_or_missing_quote | 208 |
| exchange_provenance_missing | 102 |
| delayed_or_frozen_market_data | 12 |

以 `conId`／local symbol 優先，並同時核對股票、到期日、行使價、權利方向和策略後，共有 1,748 個匹配鍵，443 個鍵有多次觀測；其中 307 個觀測群的最早和最晚時間相隔至少一個日曆日。這證明保存格式有跨日配對的資料形狀，但所有候選仍在進場品質閘門前被阻止，故不能計算實際報價回放損益或經驗勝率。

完整逐列狀態另存於 `output/verify/quote_replay_preview_20261118_statuses.json`。`scripts/label_ranking_collection.py` 現在預設只輸出摘要；需要逐列檢查時使用 `--verbose`，或使用 `--status-output <path>` 保存完整狀態。此修改只改善可觀測性，沒有放寬行情、RTH、雙邊報價、交易所來源、報價條件、OI 新鮮度或合約乘數的閘門；並修正套用模式仍顯示 `dry_run=true` 的誤導訊息。

下一個可執行工作是盤中用一個 Paper client 收集同一股票／到期日的少量有效 RTH 雙邊報價，先確認上述阻擋欄位是否能由 IBKR 實際提供，再重跑同一乾跑。只有至少一個進場和一天後退出觀測同時通過所有條件，才會產生報價回放標籤；在此之前維持 `0 labels` 和 `not_calibrated`。

## RTH 小樣本驗收（2026-11-18 00:22 香港時間）

已使用一個 Paper Gateway client 進行唯讀驗收，輸入為 AAPL 和使用者指定到期日 2026-12-18，限制排名輸出 12 行，沒有下單或 what-if。排名子程序在約 55 秒完成：完整候選宇宙 408 行，取得 12 行排名；行情上下方報價和 Live/RTH 狀態有回傳，但全部仍是 `diagnostic_only`／`execution_blocked`。本次產物：

- 排名：`output/cross_ticker_rankings/paper_20261118_002231_rth_evidence.json`
- 觀測：`output/paper_rth/collection_20261118_002231_rth_evidence.json`
- 回放預覽：`output/paper_rth/label_preview_20261118_002231_rth_evidence.json`
- 工作階段：`output/rth_evidence_sessions/rth_option_evidence_session_20261118_002231.json`
- 對帳：`output/paper_rth/reconciliation_20261118_002231_rth_evidence.json`

12 行回放預覽全部在進場品質閘門停止，沒有產生標籤。排名行共同出現 `open_interest_age_unavailable`、`open_interest_not_fresh`、`quote_condition_unverified` 和 `exchange_provenance_missing`；因此不能把有效 bid／ask 誤稱為可驗證成交，也不能用模型診斷 EV 代替可執行 EV。跨日合併資料增加至 2,912 筆，標籤仍為 0，校準狀態仍是 `not_calibrated`，對帳沒有不一致。

本次帳戶證據另有 `fx_rate_missing:JPY`：Paper 帳戶持有 JPY 股票（9984），但 IBKR 快照只取得 USD/HKD 匯率。AAPL USD 期權的美元 scope 已標示 `currency_conversion_available=true`，但全帳戶保證金／集中度不能假定 JPY 換算完成，所以工作階段整體仍是部分受阻。這不是把 JPY 數值填成零的計算錯誤；後續應在報告中把「美元期權分析可用」和「全帳戶風險／資金適用性受阻」分欄，避免把帳戶阻擋誤讀成期權公式或行情排名失敗。

本次修改後完整測試為 **921 passed、1 skipped、6 warnings，134.49 秒**；語法編譯和 `git diff --check` 亦完成。警告是現有套件的棄用提示，沒有測試失敗。

## 已修復：共同決策及帳戶範圍呈現在 Markdown 報告（2026-11-18）

本批先確認到舊版 Markdown 沒有呈現 JSON 的 `joint_decision_by_ticker_expiry`；AAPL／2026-12-18 的共同決策資料本身沒有遺失。舊版只顯示四個策略的策略內排行榜，容易令使用者看不到共同決策的動作、共同排序依據、每策略阻擋原因和診斷候選；這是報告整合缺口，不是把四策略分數直接混比的公式錯誤。

現在 Markdown 已加入獨立的「四策略共同決策」和「帳戶風險與適用性」段落：顯示 `NO_TRADE` 或可執行 winner、共同 EV／有限最大損失依據、各策略可執行數、診斷候選、阻擋原因、美元期權範圍、全帳戶 FX 和集中度風險。沒有通過品質閘門時會明確顯示「沒有可執行 winner」，不會把策略內第一名當成總體推薦；JSON 和 Markdown 已用回歸測試核對一致。

上述報告整合已於本批修復：Markdown 現在從同一份 JSON 渲染共同狀態、動作、可執行候選數、診斷候選、每策略阻擋和限制；AAPL 舊 RTH Markdown 亦已用新渲染器重建。測試新增共同決策 `NO_TRADE`、帳戶範圍及 FX 分隔案例，完整回歸為 **923 passed、1 skipped、6 warnings，129.13 秒**。

## NVDA 指定到期日 RTH 驗收（2026-11-18 00:47 香港時間）

已使用一個 Paper Gateway client 唯讀測試 NVDA、使用者指定到期日 2026-12-31，限制顯示 12 行，沒有下單或 what-if。RTH／Live 行情和完整行使價覆蓋均取得：候選宇宙 172 行，每個策略 43 行，顯示 12 行。這次同樣因帳戶中 JPY 持倉缺少 JPY/HKD 匯率而使整個工作階段標為部分受阻，但不是 NVDA 期權公式失敗。

NVDA 候選品質閘門統計：交易所來源缺失 172、OI 新鮮度未確認 172、報價條件未驗證 172、價差過闊 30、入場報價低於估算內含價值 22；可執行候選 0。共同決策為 `NO_TRADE`、可執行 winner 為無、機率未校準；最高診斷候選為認沽短倉行使價 135，診斷共同 EV 約每張 184.67 美元，只能作模型診斷，不能視為推薦。

報告中的帳戶段落把兩件事分開：JPY 只屬全帳戶 FX／範圍外持倉警告；NVDA 美元期權範圍的實際風險阻擋是帳戶集中度超過限制。兩者都不會改寫 NVDA 的期權價格、Greeks、IV 或共同模型輸入。

本次新增 12 筆觀測後，合併資料為 2,924 筆，結果標籤仍為 0，`not_calibrated` 維持不變；文件對帳狀態為 `consistent`。產物如下：

- 排名及共同決策 JSON：`output/cross_ticker_rankings/paper_20261118_004745_rth_evidence.json`
- 含共同決策的 Markdown：`output/cross_ticker_rankings/paper_20261118_004745_rth_evidence.md`
- 本次觀測：`output/paper_rth/collection_20261118_004745_rth_evidence.json`
- 回放預覽：`output/paper_rth/label_preview_20261118_004745_rth_evidence.json`
- 工作階段：`output/rth_evidence_sessions/rth_option_evidence_session_20261118_004745.json`
- 對帳：`output/paper_rth/reconciliation_20261118_004745_rth_evidence.json`

## 已修復：單股票文字報告漏接與輸出位置不清楚（2026-11-18）

使用者指出 `output/NVDA/` 沒有本次報告。確認原因為 RTH 工作階段呼叫新的排名
腳本，該腳本只寫共用 `cross_ticker_rankings` JSON／Markdown；既有 `main.py`
及 `OutputPathManager` 的股票資料夾規則沒有被改動，但兩條流程未整合文字輸出。

現在單股票排名會另外產生 `output/<股票代號>/report_<股票代號>_<原工作階段時間>.txt`，
從同一份結果及同一個渲染器呈現共同決策，JSON 和 session 均記錄 `user_report`，
終端亦印出報告路徑。多股票維持合併報告；乾跑不產生股票分析 TXT；自訂輸出
位置可指定 `--user-report-dir`。目錄對應已記錄於 `docs/REPORT_OUTPUT_LAYOUT.md`
及 `output/README.md`，沒有搬移或刪除舊證據。

已離線補產 `output/NVDA/report_NVDA_20261118_004745.txt`，並更新該次 session
的報告路徑及補產來源紀錄。沒有新增 IBKR client，沒有重抓行情或重算推薦；
原排名 JSON 的 SHA-256 前後同為
`36bf552b85e0643c226208fd52a4c168adde33dab08cc84e53496261059988b2`。
補產驗證檔為 `output/verify/nvda_report_publication_20261118.json`，文字正文
與共同 Markdown 渲染結果一致；候選數、`NO_TRADE` 及診斷 EV 均沿用原值。

本次聚焦回歸 **138 passed、2 warnings，6.28 秒**，涵蓋單股票報告位置與共同數值、
多股票不誤標、乾跑不偽造報告、自訂根目錄、離線補產不改原檔、session 路徑傳遞，
以及書本策略、摘要一致性及共同決策的既有回歸。兩個 warning 是依賴棄用提示。
本批修復範圍是輸出整合；推薦品質及經驗勝率驗證仍按前文未完成次序跟進。
