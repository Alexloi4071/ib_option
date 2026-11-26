# Implementation Plan

## 期權計算修復實施任務

- [x] 1. 修復 Module 16 Theta 單位問題





  - [x] 1.1 修改 `calculate_theta` 方法返回每日 Theta


    - 在 `module16_greeks.py` 中修改 `calculate_theta` 方法
    - 將年化 Theta 除以 365 轉換為每日值
    - 添加日誌記錄年化值和每日值
    - _Requirements: 1.1, 1.4_
  - [x] 1.2 編寫 Theta 轉換屬性測試


    - **Property 1: Theta 每日轉換正確性**
    - **Validates: Requirements 1.1, 1.3**
  - [x] 1.3 更新報告輸出格式標註單位為「$/天」


    - 修改報告生成代碼中 Theta 的顯示格式
    - _Requirements: 1.2_


- [x] 2. Checkpoint - 確保 Theta 修復測試通過




  - Ensure all tests pass, ask the user if questions arise.

- [x] 3. 修復 Module 22 Short Put ITM 過濾





  - [x] 3.1 添加 Short Put 過濾邏輯


    - 在 `module22_optimal_strike.py` 的 `_analyze_single_strike` 方法中添加過濾
    - 過濾 ITM Put（行使價 >= 當前股價）
    - 過濾高 Delta Put（|Delta| > 0.35）
    - 過濾距離過近的 Put（距離 < 3%）
    - 添加日誌記錄跳過原因
    - _Requirements: 2.1, 2.2, 2.3, 2.4_
  - [x] 3.2 編寫 Short Put 過濾屬性測試


    - **Property 2: Short Put 過濾完整性**
    - **Validates: Requirements 2.1, 2.2, 2.3**
  - [x] 3.3 添加安全概率字段到推薦結果


    - 在 `StrikeAnalysis` 中添加 `safety_probability` 字段
    - 在推薦理由中顯示安全概率（1 - |Delta|）
    - _Requirements: 2.5_

- [x] 4. Checkpoint - 確保 Short Put 過濾測試通過





  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. 修復 Module 23 IV Rank 數據驗證





  - [x] 5.1 添加歷史數據長度驗證


    - 在 `module23_dynamic_iv_threshold.py` 中添加數據長度檢查
    - 添加數據質量評估（sufficient/limited/insufficient）
    - 添加可靠性標記（reliable/moderate/unreliable）
    - _Requirements: 5.1, 5.4_

  - [x] 5.2 更新報告顯示數據天數和警告

    - 在報告中顯示使用的歷史數據天數
    - 當數據少於 252 天時顯示警告
    - _Requirements: 5.2, 5.3_
  - [x] 5.3 編寫 IV Rank 數據驗證屬性測試


    - **Property 4: IV Rank 數據質量標記**
    - **Validates: Requirements 5.2, 5.4**

- [x] 6. Checkpoint - 確保 IV Rank 驗證測試通過





  - Ensure all tests pass, ask the user if questions arise.

- [x] 7. 確認 Module 17 ATM IV 提取方法






  - [x] 7.1 檢查現有 ATM IV 提取功能

    - 檢查 `module17_implied_volatility.py` 是否已有類似方法
    - 如果沒有，新增 `extract_atm_iv_from_chain` 方法
    - 確保返回小數形式的 IV
    - _Requirements: 3.1_

- [x] 8. 修復 Module 15 使用 ATM IV





  - [x] 8.1 新增支持 ATM IV 的計算方法


    - 在 `module15_black_scholes.py` 中新增 `calculate_option_price_with_atm_iv` 方法
    - 確保 `atm_iv` 參數可選（向後兼容）
    - 添加 IV 來源標識到結果
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 8.2 編寫 ATM IV 準確性屬性測試

    - **Property 3: ATM IV 理論價格準確性**
    - **Validates: Requirements 3.4**

- [x] 9. Checkpoint - 確保 Module 15 修復測試通過





  - Ensure all tests pass, ask the user if questions arise.

- [x] 10. 修復 Module 3 套戥水位使用正確 IV





  - [x] 10.1 修改套戥水位計算使用 ATM IV


    - 在 `module3_arbitrage_level.py` 中調用 Module 15 的新方法
    - 傳入 ATM IV 作為優先波動率
    - 添加 IV 不一致警告檢測
    - _Requirements: 4.1, 4.2, 4.4_
  - [x] 10.2 更新報告顯示 IV 來源


    - 在套戥水位報告中顯示使用的 IV 值和來源
    - 顯示 IV 不一致警告（如果有）
    - _Requirements: 4.3_

- [x] 11. 集成測試



  - [x] 11.1 測試 Module 17 → Module 15 集成


    - 驗證 ATM IV 正確傳遞到 BS 計算
    - 驗證 ATM IV 不可用時的回退邏輯

  - [x] 11.2 測試 Module 17 → Module 15 → Module 3 集成
    - 驗證套戥水位使用正確的 IV 來源

    - 驗證 IV 不一致警告的觸發
  - [x] 11.3 生成測試報告驗證所有修復


    - 運行完整的 GOOG 分析
    - 驗證報告中的所有修復項目正確顯示

- [x] 12. Final Checkpoint - 確保所有測試通過







  - Ensure all tests pass, ask the user if questions arise.
