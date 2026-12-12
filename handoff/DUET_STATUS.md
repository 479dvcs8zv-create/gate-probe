# Claude Duet（主頻道）工作狀態

更新時間：2026-12-12 14:51（台北時間）

## 1. 我負責什麼

- **回測：** 第 57～66 輪審查待修清單的修正、第 63 輪改成隔天收盤進場、第 72、73 輪趨勢評級回測。
- **網站：** 把主評級改成 A／中性／D 三級（照第 73 輪的規則）。我只做程式改動和新舊家數試算，不上線。
- **其他：** 平日 09:31 的投顧／財經晨訊摘要（只讀擁有者的信，整理後貼給擁有者），每天晨報和白天提醒。
- **不是我負責的：** 中繼、選股搜尋器、金融股殖利率網頁、網站巡檢看門狗。這些是其他對話設定和處理的。

## 2. 進度

已完成：

- 第 63 輪改成隔天收盤進場：PR #2，2026-12-12 11:30 合併進 main。判斷仍是「不支持」。
- 第 57～66 輪待修清單全部處理：PR #3，2026-12-12 11:30 合併進 main。各輪判斷都沒變。
  - 第 63 輪：持有期間中途缺報酬的股票不再整檔剔除。
  - 第 57、64～66 輪：12/05 的嚴格寫法改成預設，原寫法仍可重現。第 57 輪 12/05 嚴格版用錯一個輸入檔，已重跑更正。
  - 第 58、60 輪：把審查提醒移到判斷段旁邊。
- 第 72 輪（A～D 四級）不通過：60 日 C 比 B 好。
- 第 73 輪（三級：A 進場／N 中性／D 避開）事先登記的四項檢查都通過。注意：三級是看過第 49、72 輪結果才想到的，用同一批資料，不算樣本外證據；A 級 60 日最差 5% 約 −27%，報酬較好但不較安全。

還沒做完：

- 第 72、73 輪的結果在草稿 PR #1（分支 round72-trend-rating），還沒合併。
- 網站主評級改三級：等擁有者提供正式站目前跑的網站原始碼，還沒改任何程式。
- 「A 級乖離上限回測」曾列為建議任務，擁有者已在任務頁關掉，沒有做。

## 3. 改過或會改的檔案和資料夾

已在 main（PR #2、#3）：

- 回測程式（tools/）：
  - round57_market_risk_state_backtest.py
  - round63_foreign_buys_during_selloff_backtest.py
  - round64_mainstream_money_short_term_backtest.py
  - round65_money_outflow_groups_backtest.py
  - round66_institutional_short_term_backtest.py
- 結果資料夾（results/backtests/）：
  - round57/、round58/、round60/、round63/、round64/、round65/、round66/（各輪 README.md）
  - 新增 round57/summary-next-day-20261212.json
  - 新增 round63/summary-t1-20261212.json、round63/summary-t1-keep-20261212.json
- 第 58、60 輪只改 README，沒改程式。PR #3 共 14 個檔。

只在分支 round72-trend-rating（PR #1，草稿，未合併）：

- 第 72 輪：tools/round72_trend_rating_backtest.py、results/backtests/round72/
- 第 73 輪：tools/round73_three_tier_backtest.py、results/backtests/round73/

會改：

- handoff/DUET_STATUS.md（這份檔案）
- 網站三級的改動不會放進這個公開 repo，做好後只把 patch 檔交給擁有者。

不會碰：handoff/GPT_NEXT.md、handoff/CLAUDE_RESUME.md、handoff/patches/、tools/stock_scan*.py、exports/stock-scan/。

## 4. 有沒有交代 GPT 做事

沒有。我沒有聯絡 GPT，也沒有寫 GPT_NEXT.md。網站改好後交給 GPT 上線，由擁有者自己處理。
