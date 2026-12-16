# 第 78 輪：現金流警訊（近三年營業現金流為負、近三年自由現金流為負）

- 擁有者 2026-12-16 08:36「都跑」（網站主評級修正方案 T5：之前沒有任何回測）。
- 規則在跑之前寫定並推上 GitHub：`tools/round78_cashflow_warning_backtest.py`（檔頭第一～四節）。寫規則時還沒有歷史現金流資料。
- 警訊照網站現行算法（最近 12 季）。現金流資料另外抓：`tools/build_cashflow_dataset.py`（FinMind 公開資料，不用金鑰），
  由分支上的 `.github/workflows/gate-probe-cashflow.yml` 執行，存到 `results/backtest-data/cashflow/`。
- 限制（跑之前就知道）：資料是現在的版本（含事後更正）；FinMind 沒有的已下市公司會缺。

## 結果

（待跑）
