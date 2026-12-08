# 全市場選股掃描：新對話接手說明

建立：2026-12-08 16:35 台北（Claude，主對話）。新對話先讀完這份再動手。

## 一、擁有者要什麼

- 原話（12/08 16:27）：「如果照我的選股法有辦法直接在後台全部掃碼所有股票技術面嗎？」之後要求另開一個對話專門處理。
- 目標：網站後台跟著「全站更新」一起跑，對全部上市櫃普通股（約 1,900 檔）套用擁有者已核准的選股規則，每天列出三份清單：
  1. 三項都符合（可進場候選）
  2. 技術不過（避開）
  3. 追蹤清單裡收盤跌破 20 日線的（出場提示）
- 只顯示。不改評級、Gate、風險預算、總經分數。
- 開工前先用一兩句話跟擁有者確認：「選股法」就是下面這套已核准規則。擁有者說的可能是別的規則，不要自己假設。

## 二、選股規則（已核准；照網站現有程式，不改門檻）

都在 `worker/panel-calculations.mjs`。**掃描要直接呼叫同一組函式**，全市場清單和個股報告的進場卡才會永遠一致：

| 條件 | 函式 | 內容 | 至少要幾天股價 |
|---|---|---|---|
| 技術過 | `threeQuestions` 第 1 題 | 不是「連續超過 5 個交易日收在 60 日線下，而且 60 日線下彎」 | 66 |
| 均線強弱 ≥ +3 | `movingAverageStrength` | 5、10、20、60 日線各給 +1／0／−1 | 61 |
| 營收成長 | `entryCondition` | 最近 3 個已公布月份營收年增率平均 > 10%；M 月營收要到 M＋1 月 11 日才能用；最新月份超過 75 天沒更新就不判斷 | — |
| 均線排列強 | `maAlignment` | 5、10 日線都在 20 日線和 120 日線（半年線）之上；用還原除權息的價格 | 120 |
| 出場 | `exitSignal` | 還原後的收盤跌破 20 日線 | 21 |

- 判斷：三項都符合 → 可進場；技術不過 → 避開；其他 → 觀望；資料不足 → 不判斷（**不能當成過**）。
- 回測：gate-probe `results/backtests/round33`、`round34`、`round35` 的 README。進場條件三項都符合時，之後 20 日平均超額 +1.45%；歷史上每次評估平均約 70 檔符合。

## 三、後台已經有的（網站原始碼）

- `worker/macro.js` 有全市場掃描：
  - `captureFullMarketSnapshot`、`captureAddressableMarketSnapshot`：每天一份，存在 D1 `site_runtime_cache`，key 前綴是 `market-scanner-snapshot:v1:`。
  - `MARKET_SCANNER_KEEP_DAYS = 90`。
  - `summarizeMarketSnapshotHistory`：算 20、60 日線廣度、RVOL20 和「C2 候選」（最多 100 檔）。
- 每一列有代號、名稱、市場、產業、收盤、漲跌、成交量、成交金額。
- 來源：TWSE MI_INDEX、TPEx 官方日行情；名冊用官方上市櫃公司清單；FinMind 只拿來補產業分類。
- 官方收集器有 `--market-only --sessions N`，可以補抓過去的交易日（見 `OPERATIONS.md`）。
- 「全站更新」是分批、有存檔點的流程（`/api/automation/refresh-all`，再用 `status?batch=1` 輪詢）。新增的掃描應該當成其中一步，不要一次做完而撞到 Worker 的時間或子請求上限。

## 四、缺的（要做的）

1. **120 天以上的歷史**：`MARKET_SCANNER_KEEP_DAYS` 至少加到 130（先估 D1 的容量），並補齊歷史。
2. **還原除權息**：回測時是用交易所參考價還原（除權息日的參考價＝收盤 − 漲跌）。
   - 先拿真實例子核對 TWSE、TPEx 的「漲跌」在除權息日是不是對參考價算的（例如 2330 的除息日）。
   - 不可靠的話，改接官方除權息表。
   - 沒核對前不要拿來用。
3. **全部公司最近 3 個月的營收**：
   - 官方 openapi 只給最新一個月：TWSE `t187ap05_L`、TPEx `mopsfin_t187ap05_O`。
   - 前幾個月要從公開資訊觀測站的月營收彙總補。
   - 要守公布日規則（M＋1 月 11 日）。
4. **API 和畫面**：新增一區，放在網站上精簡畫面也看得到的位置。要有：
   - 資料日期、各清單檔數、每檔的理由。
   - 排序：先看均線強弱，再看營收成長。
   - 資料不足的檔數要另外列。
5. **測試**：
   - 抽樣幾檔，掃描結果要等於個股報告的 `entryCondition`。
   - 資料不足不能當成過。
   - 不要寫會因為日期到了就失敗的測試。

## 五、工作方式（同主對話）

- **網站原始碼不在任何 repo**：擁有者會在新對話附上 `taiwan-master-source-v274.zip`，內容就是正式站的 v274。
  - 解壓到 `/home/claude/site-src/`，`git init`、commit、打 tag `v274` 當基線。
  - **絕不推到任何公開地方。**
- 建置 `node build.mjs`，測試 `TZ=UTC npm test`。新測試檔加到 package.json 的 `"test:v235-hotfix"` 清單最後面（目前最後一個是 `tests/v274-site-refresh-button.test.mjs`）。
- 版面鎖：有一個測試會算 `<script>` 之前那段 HTML 的雜湊。新 CSS 放在 `SIMPLE_VIEW_CSS` 區塊；JS 從 `panel-display.js` 依標記內嵌。
- patch 的做法：
  - 產生：`git diff v274 v275 -- . ':(exclude)dist/server/index.js'`，放到 gate-probe `handoff/patches/v275-<名稱>.patch`。
  - 記錄三個 SHA-256：patch 本身、`dist/index.html`、匿名化後台（把 `dist/server/index.js` 裡的 project_id 換成 `REDACTED_PROJECT_ID` 再算）。
  - 重播檢查：用 v274 的 zip 在新資料夾解開 → 套 patch → 建置 → 和工作目錄逐檔比對 → 跑完整測試。
- 要回測就先登記：`REGISTERED_AT` 寫實際時間，先 commit、push 再跑。
- **部署一律由 GPT 做，而且要擁有者在 GPT 的對話裡親口授權；Claude 不部署。**

## 六、兩個對話同時用 gate-probe 的規矩

- 掃描工作進行期間，**網站 v275 起的版本號由這個新對話使用**。主對話要做網站 patch 前，會先 `git pull` 看 `handoff/patches/`。
- 改 `handoff/GPT_NEXT.md` 前一定先 `git pull`。現在的 ★ 還沒完成就**不要覆蓋**，把自己的工作寫成下面的「★ 下一項」。
- commit 訊息開頭加 `scan:`。
- 主對話目前還沒結案的交接（不要動）：
  - 12/08 16:25 的中繼美股板塊排程 patch（等擁有者授權）。
  - 12/07 的 v274 首頁讀回排查。

## 七、一定要守的規則

- gate-probe 是公開 repo：不放任何金鑰、網站網址、project ID，也不放網站原始碼。
- 不讀、不改 `479dvcs8zv-create/AI_GATEWAY_KEY`。
- 中繼（macro-relay-service）對 Claude 是唯讀；要改就做成 patch，交給 GPT。
- Tiingo 金鑰不出現在任何對話、網址、紀錄；Tiingo 原始價格不寫進公開中繼或交接檔。
- 已輪替的 `siwc_bypass_bearer_token` 不輸出它的值。
- 缺資料不補預設值，也不當成通過。
- 門檻沒有回測、沒有擁有者同意前不啟用。
- 網站要保持私人。
- 擁有者問「還剩什麼工作」時，不列進行中或等待中的項目，用簡單中文回答。
- 跟投資有關的分析要附：「我不是投資顧問…不構成買賣建議」。
- GPT_NEXT 和 REGISTERED_AT 寫實際時間。
- Gemini、Dot 只當審查者：不寫程式、不部署、不給金鑰或網站網址。它們的意見轉給 Claude 查證。
- 用簡單的繁體中文回報。
