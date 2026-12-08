# 配息率：新對話從這裡開始

擁有者 2026-12-08 19:49：配息率從選股搜尋器拿掉，另開對話做。

## 已有的資料（gate-probe）
- 股利分派公告：`results/backtest-data/dividends/dividends.csv.gz`（公開資訊觀測站 t108sb27，公告民國 109～115 年，上市＋上櫃）。
  欄位：ann_year、market、code、name、period（股利所屬期間）、cash_earnings、cash_reserve、stock_earnings、stock_reserve、ex_div_date、ann_date。
  工具 `tools/build_dividends.py`；workflow `gate-probe-dividends`（每月 1、16 日重抓最近兩個公告年度，可手動觸發）。
- EPS：`results/backtest-data/eps/eps.csv.gz`（每季累計 eps_ytd，民國 102 年起；只手動觸發 `gate-probe-eps` 更新）。

## 搜尋器裡試過的算法（commit e42c8a2 的 `payout_index`，已拿掉）
- 每年配息率＝該會計年度現金股利（盈餘＋公積發放的現金；季配、半年配加總）÷ 該年度 EPS（第 4 季累計）。
- 依「股利所屬期間」的年度歸屬；同一檔同一除息日只算最新公告；期間寫「不適用」的用除息年減 1。
- 五年平均＝五年現金股利合計 ÷ 五年 EPS 合計（五年 EPS 都要有）。
- 抽查：台積電 2023～2025 現金股利 13、17、22 元，五年平均 35.9%；中華電約 100%；大立光約 50%。
- 2026-12-08 有五年平均的：1,527／1,989 檔。
