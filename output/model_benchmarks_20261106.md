# 期權模型數值基準驗證

- 狀態：**PASS**
- 通過：33
- 失敗：0
- 這不是歷史勝率校準；模型概率聲明保持關閉。

| 檢查 | 狀態 | 實際值 | 參考值 | 容差 |
|---|---|---:|---:|---:|
| european_call_no_dividend | pass | 8.639265692360432 | 8.639265692360432 | 1e-10 |
| european_call_no_dividend_delta | pass | 0.5209713572836323 | 0.5209713572836323 | 1e-10 |
| european_call_no_dividend_gamma | pass | 0.017037860843820567 | 0.017037860843820567 | 1e-10 |
| european_call_no_dividend_theta | pass | -0.03240438265552667 | -0.03240438265552667 | 1e-10 |
| european_call_no_dividend_vega | pass | 0.3450166820873664 | 0.3450166820873664 | 1e-10 |
| european_call_no_dividend_rho | pass | 0.32593402527002097 | 0.32593402527002097 | 1e-10 |
| european_put_no_dividend | pass | 10.154649353122444 | 10.154649353122444 | 1e-10 |
| european_put_no_dividend_delta | pass | -0.4790286427163677 | -0.4790286427163677 | 1e-10 |
| european_put_no_dividend_gamma | pass | 0.017037860843820567 | 0.017037860843820567 | 1e-10 |
| european_put_no_dividend_theta | pass | -0.014276635573247747 | -0.014276635573247747 | 1e-10 |
| european_put_no_dividend_vega | pass | 0.3450166820873664 | 0.3450166820873664 | 1e-10 |
| european_put_no_dividend_rho | pass | -0.4354313521856941 | -0.4354313521856941 | 1e-10 |
| european_call_continuous_dividend | pass | 7.701148463539667 | 7.701148463539674 | 1e-10 |
| european_call_continuous_dividend_delta | pass | 0.47990903999396756 | 0.47990903999396745 | 1e-10 |
| european_call_continuous_dividend_gamma | pass | 0.01673814336755854 | 0.016738143367558536 | 1e-10 |
| european_call_continuous_dividend_theta | pass | -0.026644125621443398 | -0.026644125621443398 | 1e-10 |
| european_call_continuous_dividend_vega | pass | 0.3389474031930604 | 0.3389474031930603 | 1e-10 |
| european_call_continuous_dividend_rho | pass | 0.3021731665189281 | 0.30217316651892806 | 1e-10 |
| european_put_continuous_dividend | pass | 11.07406334952396 | 11.074063349523954 | 1e-10 |
| european_put_continuous_dividend_delta | pass | -0.5015156477538096 | -0.5015156477538096 | 1e-10 |
| european_put_continuous_dividend_gamma | pass | 0.01673814336755854 | 0.016738143367558536 | 1e-10 |
| european_put_continuous_dividend_theta | pass | -0.018252734568408292 | -0.01825273456840829 | 1e-10 |
| european_put_continuous_dividend_vega | pass | 0.3389474031930604 | 0.3389474031930603 | 1e-10 |
| european_put_continuous_dividend_rho | pass | -0.45919221093678686 | -0.459192210936787 | 1e-10 |
| put_call_parity_reference | pass | -3.3729148859842795 | -3.3729148859842866 | 1e-12 |
| european_iv_round_trip | pass | 0.31 | 0.31 | 0.0002 |
| european_iv_converged | pass | True | True | None |
| american_call_no_dividend_crr_convergence | pass | 8.642820825259546 | 8.639265692360432 | 0.05 |
| american_put_early_exercise_nonnegative | pass | 20.364057006096896 | 19.29210927106763 | 0.0 |
| standard_contract_multiplier | pass | 100.0 | 100.0 | 0.0 |
| premium_to_contract_cost | pass | 235.0 | 235.0 | 1e-12 |
| same_day_expiry_positive_before_close | pass | 5.7077625570776254e-05 | 5.7077625570776254e-05 | 1e-12 |
| same_day_expiry_zero_after_close | pass | 0.0 | 0.0 | 1e-12 |
