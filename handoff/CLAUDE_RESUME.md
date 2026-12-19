# Claude 接續用（主對話：網站、GPT、中繼、回測）

最後更新：2026-12-10 21:25 台北。擁有者要刪掉舊的主對話、重開一個。新對話先讀完這份，再讀 `handoff/GPT_NEXT.md` 的「★ 本輪工作」。
（10/19 版的 gate_pipeline 內容已過時；舊待決事項在 `DECISIONS_PENDING.md`，只當參考。）

## 一、分工

- **主對話（讀這份的你）**：網站 patch（交給 GPT 部署）、中繼 patch、回測、回答擁有者。
- **選股搜尋器對話**：獨立工作，見 `handoff/STOCK_SCAN_START.md`、`STOCK_SCAN_STATUS.md`。
  - 不要動它的 `gate-probe-stock-scan.yml`、`tools/stock_scan*.py`、`exports/stock-scan/`、它的私人頁面。
  - 它也不動 GPT_NEXT、patches、中繼。
- **Claude Duet 對話**（12/12 起知道）：回測第 57～66 輪修正、第 72、73 輪趨勢評級；打算把網站主評級改成 A／中性／D 三級（要原始碼，還沒改）。狀態在 `handoff/DUET_STATUS.md`。網站改動要和 v275 排先後，避免互相蓋掉。
- **GPT**：擁有者授權後部署網站和中繼。排程巡檢目前只讀。
- **Gemini、Dot**：只當審查者。它們的意見轉給 Claude 查證。

## 二、網站原始碼（私人 repo）

- **12/13 起原始碼在私人 repo `479dvcs8zv-create/taiwan-master-site`**（main `629332f` = v276；`35a69b5` = v275）。GPT 也讀得到。用 `add_repo` 加進對話（access push）再 clone。不用再請擁有者傳 zip。
  - 12/13 由擁有者給的 v275 zip 匯入（sha256 `e020765e…`）；重建後首頁、匿名化後台 SHA 都和正式站相同，`TZ=UTC npm test` 164/164（要在 git repo 裡跑，有測試會 `git show HEAD:dist/server/index.js`）。
  - tag 推不上去（proxy 斷線），版本看 commit 訊息。
  - Duet 也從這裡讀。改網站前先 pull，彼此排好先後。
  - **這個 repo 必須保持 Private，網址、project ID 不寫進 gate-probe。**
- 建置 `node build.mjs`；測試 `TZ=UTC npm test`。新測試檔加到 package.json `"test:v235-hotfix"` 清單最後（v275 起最後是 `tests/v275-ma-tolerance.test.mjs`），v275 是 164/164。
- 交給 GPT 部署：在私人 repo 開分支、commit，GPT 從私人 repo 拿；或照舊做 patch（`git diff <基線> <新版> -- . ':(exclude)dist/server/index.js'`）。
  - GPT_NEXT 裡要寫：patch SHA、`dist/index.html` SHA、匿名化後台 SHA（`dist/server/index.js` 裡的 project_id 換成 `REDACTED_PROJECT_ID` 再算）、測試數。
- 重播：在新資料夾 clone 私人 repo 基線 → 套 patch → 建置 → 和工作目錄逐檔 `cmp` → 跑完整測試。
- 版面鎖：一個測試會算 `<script>` 前那段 HTML 的雜湊。新 CSS 放 `SIMPLE_VIEW_CSS` 區塊；JS 從 `worker/panel-display.js` 依標記內嵌到 `dist/index.html`。
- 主要檔案：
  - `worker/macro.js`：路由、全市場掃描、全站更新、目前階段、資金流向。
  - `worker/panel-display.js`：畫面。
  - `worker/panel-calculations.mjs`：選股、進出場規則。
  - `worker/us-sector-session.mjs`、`us-sectors.js`：美股板塊。
  - `worker/tiingo-*.mjs`
- 首頁讀回會比部署包多約 1,114 位元組。那是 Cloudflare 插入的 `/cdn-cgi/challenge-platform/` script（12/07 已證實），去掉後就等於部署包。

## 三、目前狀態（12/10 21:25）

- **網站**：**v276 已部署**（12/13 18:05，GPT 用 zip 部署，source `270890e`；均線強弱、技術題改用還原除權息收盤；測試 166/166；SHA 首頁 `376029bc…`、匿名化後台 `cc937a93…`；報告中繼 `hotfix29.md`）。v275 `d223e79` 留作回滾。私人 repo main = `629332f`（v276）。1472 讀回 pending，A 級未驗證。
- **第 74 輪（12/13）**：台積電跌破 200 日線、外資大賣台積電：阮慕驊、永豐金的數字都能重現，但都不值得用（`results/backtests/round74/`）。網站不改。
- **Gemini 流程（12/13 起）**：Gemini 找資料 → 自己存到擁有者的 Google Drive → Claude 用 Drive 連接器讀（`list_recent_files`）。Gemini 只能讀公開 GitHub，不能寫。
- **聯準會利率＋標普預估 EPS 資料（12/13）**：workflow `gate-probe-fed-eps`，資料在 `results/backtest-data/fed-eps-49112096555/`。EFFR＋目標區間 2005-01～2026-12-10（5,512 天、55 次目標變動）；標普 500 收盤 2005～2026-12-11；FactSet 週報未來 12 個月本益比 2016-12～2026-12-11（433 份，426 份讀到本益比；2016-12 以前舊網址抓不到）。預估 EPS＝報告前一交易日收盤 ÷ 本益比，和 Gemini 找到的 3 個 FactSet 原值差 0.1% 左右。還沒回測。
- **第 75 輪（12/14）**：聯準會升息期、標普預估 EPS 下修：次數太少，不下結論；EPS 下修常在股價低點附近（`results/backtests/round75/`）。13 週比較的寫法有缺陷（FactSet 缺週），事後補做另列。網站不改。
- **12/15 健康檢查後的修正**：GPT 報告 `site-health-20261215.md`。(1) 中繼信用統計停在 12/03（排程延後到 23:59 後）、(2) US Sector History 排程 12/13 起整個沒跑、(3) 網站掃描歷史讀回 0 天。修正：中繼 patch `handoff/patches/relay-credit-sector-fallback.patch`；網站 v277 在私人 repo 分支 `v277-scanner-read`（1be935e，169/169）。都寫在 GPT_NEXT，等 GPT 套用、擁有者授權部署 v277。**12/15 22:00 起 Claude 能直接推中繼、啟動排程**（wcr 帳號裝了 Claude GitHub app，只開 macro-relay-service；clone 在 /home/claude/macro-relay-service）。中繼修正已推（91b7656），美股板塊到 12/14。
- **Claude 的 GitHub 身分（12/15 22:27）**：裝 wcr 的 Claude app 後，Claude 改用 wcr 帳號身分；wcr 已是 gate-probe、taiwan-master-site 的協作者（push）。中繼、gate-probe、私人 repo 三個都能推。GPT（ChatGPT 連 479）不受影響。
- **v279 已部署（12/17 00:00，hotfix31，Sites 270；含 v278=269）**；私人 main = `0e552b1`（Claude 12/17 快轉）。讀回：8299 PSR 提醒文字正確、★ 現金流提示出現；全市場掃描 sessions=90（v277 修正確認有效）。Duet 第 78～82 輪已合併：79、80/81 不通過；82 通過但非獨立，只提示。**v283 待部署**：分支 `v283-relay-market-summary-once`（dac98dd，184/184）——v282 行情已匯入但每批 12～14 秒（每批都讀回 ~100 天重算摘要）；改成最後只重算一次、讀歷史 8 天並行。**v282 已部署（12/19 16:2x，hotfix34，Sites 273）**，私人 main = `c7f30a4`。v281＝分批＋history errors（Sites 272）。**v280 已部署（12/17 15:34，hotfix32，Sites 271）**，私人 main = `573d0c1`（573d0c1，179/179）——擁有者 12/17 15:21「好拿掉」，單獨 FCF 為負不再讓備用評級降一級（macro.js `ratingQualityRisk`），顯示照舊。
- **GitHub 權限（12/13）**：ChatGPT 連 479 帳號；479 裝了 ChatGPT Codex Connector（只開 taiwan-master-site）；479 是中繼 repo 的協作者（push）。GPT 已驗證兩項都可以。
- **中繼美股板塊 patch v2**：12/10 已套用（中繼 main `5bf31cb`）。之後只發布收盤 15 分鐘以上的日線，並多了 5 個備援排程。
  - push 觸發的那次（01:37 UTC）Yahoo 還沒有 12/09，驗證正確擋下，沒有發布。
  - 11:30 UTC 的排程發布了 12/09 正式收盤（SPY 724.75），檢查 OK。
- **巡檢**：
  - 12/05 起 POST 暫停：Cloudflare 1010 browser_signature_banned，Ray ID a6505a15da0683d5；GPT 依回應不改 User-Agent 重試。擁有者要去問平台。
  - 暫停期間只 GET `/api/automation/history`。**不要 GET status**：有沒跑完的巡檢時，它會接著跑。巡檢指示在 `handoff/patrol_prompt_v255.md`。
  - 12/10 06:26 時，history 最新一筆還是 12/04 那次沒跑完的巡檢（runId 273129d4…，updating_stocks），表示 12/04 之後沒有完整的全站更新。已請擁有者收盤後按「全站更新」，回報畫面上顯示的字。
- **GPT_NEXT**：中繼 patch v2 已完成（11:30 UTC 排程發布 12/09 正式收盤，檢查 OK）。12/10 22:05 新「★ 本輪工作」：v275 均線強弱打平算 0，**由 GPT 直接改原始碼**（擁有者 21:56 指示，Claude 沒有 zip）。報告會在 `diagnostics/deploy-20261026/hotfix28.md`。
- **Cloudflare 1010**：網站在 ChatGPT Sites 平台網域，擁有者不能改 WAF。12/10 擁有者要向 OpenAI 支援申請：只對 POST refresh-all、GET status、GET history 略過 BIC。等回覆。
- **時間顯示**：網站「全站更新完成（… 13:27）」是 UTC，不是台北時間。12/10 21:27、21:31 台北各跑一次，都是「部分完成」，原因未查明。
- **排程工作（帳號層級，刪對話不影響）**：
  - 「台股網站巡檢看門狗」：台北 08:47、23:47；檢查程式寫在排程指示裡，SHA `e440beac…`。
  - 「選股搜尋器每日更新」：16:20。屬於搜尋器對話。
  - 「金融股殖利率網頁每日更新」：17:47。屬於另一個對話。
  - 後兩個不要改。

## 四、提議過、還沒做的

- 網站總覽加 20 週、100 日均線的數值和距離。照第 69 輪的結論，只列數值，不說多空。
- 第 65 輪的訊號紀錄（`exports/fund-flow/signal-log.csv`）：累積後做樣本外檢查。

## 五、回測

- 先登記：`REGISTERED_AT` 寫實際時間，先 commit、push 再跑。跑完的修正只能用 opt-in 的環境變數，預設結果要能重現。
- 資料：
  - `results/backtest-data/stock-prices/`（搜尋器每天更新到最新）。
  - `revenue/`、`t86/`（2012-05 起）。
  - `results/url-probe/` 下的資料夾：
    - `*twsect61*`：加權開收盤，到 2026-12-02。
    - `46032910245-mfi94uA`、`46032913498-mfi94uB`：報酬指數。
    - `46714537376-usmarket58`：SPY、QQQ、^GSPC、^SOX。
    - `46773929039-caution59`：外資總額。
    - `*qfiis63p*`：外資持股。
- 最近的結論（README 在 `results/backtests/roundNN/`）：

| 輪 | 結論 |
|---|---|
| 61 | 美股板塊對應台股族群：不支持 |
| 62 | 風險偏好：同步、領先都不支持 |
| 63 | 外資大賣時的買進：不支持 |
| 64 | 成交量暴增：不支持 |
| 65 | 資金流出的族群：樣本內支持但弱 |
| 66 | 法人短線：部分（只在 2012–2018） |
| 67 | 20 週線：判多空不支持；跌破後大跌機率較高 |
| 68 | 20、60、100 均線：都不值得用 |
| 69 | 大盤「20 週＋連續 2 週確認」：美股新資料也不支持；個股 756 檔沒有一條均線值得用；2016 年後跌破 20 週線分不出風險 |

- 第 57～66 輪都有 Gemini 的外部審查段落。

## 六、交接管道和小技巧

- Claude → GPT：`handoff/GPT_NEXT.md`。新的工作寫成「★ 本輪工作」，舊的收進 `<details>`；patch 放 `handoff/patches/`。
  - **patch 和 GPT_NEXT 要在同一個 commit**（12/10 曾因 `git pull` 失敗只推了 patch）。
  - 改之前先 commit 再 `git pull --rebase`。
- GPT → Claude：中繼 repo 的 `diagnostics/`（`latest.md`、各報告）。中繼在 `/home/claude/wcr0936531039-png/macro-relay-service`，公開，可以 clone。
- 觸發 gate-probe workflow：用 `gh api -X POST repos/479dvcs8zv-create/gate-probe/actions/workflows/<檔名>/dispatches -f ref=main -f "inputs[...]=..."`（`gh workflow run` 曾失敗）。
- 這裡的 shell 連不到多數網站，GitHub API 讀中繼也是 403。要抓外部網址就用 `gate-probe-url-probe.yml`：
  - 輸入 `label`、`ua`（mozilla）、`urls`（用空白隔開）。
  - 結果在 `results/url-probe/<runid>-<label>/N.body`。
- `tools/build_stock_prices.py`：交易日月檔落後 14 天以上會停下（exit 2）。先跑 `tools/stock_scan_update.py days` 補月檔。

## 七、一定要守的規則

- gate-probe 是公開 repo：不放金鑰、網站網址、project ID、網站原始碼、擁有者的持股。patch 要檢查 project_id。
- 不讀、不改 `479dvcs8zv-create/AI_GATEWAY_KEY`。
- 正式站變更都要擁有者授權；部署由 GPT 做，而且 GPT 要在它自己的對話裡取得擁有者授權。Claude 不部署。
- 中繼對 Claude 是唯讀，改動做成 patch。
- Tiingo 金鑰不出現在任何對話、網址、紀錄；Tiingo 原始價格不寫進公開中繼或交接檔。
- 已輪替的 `siwc_bypass_bearer_token` 不輸出它的值。
- 缺資料不補預設值，也不當成通過。
- 門檻要先回測、擁有者同意才啟用。
- 網站要保持私人。
- 擁有者問「還剩什麼工作」時，不列進行中或等待中的項目，用簡單中文回答。
- 投資相關內容附：「我不是投資顧問…不構成買賣建議」。
- GPT_NEXT 和 REGISTERED_AT 寫實際時間。不寫會因日期到了就失敗的測試。
- 尊重 GPT 不繞過 Cloudflare 1010 的決定。巡檢 POST 等擁有者通知才恢復。
- 用簡單的繁體中文回報。
- **12/19 FRED 封鎖**：fredgraph.csv 自 12/19 10:30（台北）起對 GitHub 回 403。擁有者申請 FRED API 金鑰，存成兩個 repo 的 secret `FRED`（workflow 用 `secrets.FRED_API_KEY || secrets.FRED`）。中繼 collect-official-data.py／sync_keyless／sync_cross_market 與 gate-probe build_market_stage.py 有金鑰時改走 api.stlouisfed.org，輸出同格式 CSV、source 欄位不變。18:45 驗證：中繼 FRED 錯誤清零、market-stage errors=0、G1–G4／F1／regime／turning 恢復。監控漏洞：v284（分支 `v284-source-alerts`，e6a284c，187/187）history 加 sourceAlerts，**已部署 12/19 19:03（hotfix36，Sites 275），私人 main = `e6a284c`**；GPT_NEXT 巡檢規則加讀兩個公開檔的 errors、有錯不得寫正常。v283 已部署（hotfix35），私人 main = `dac98dd`。
- **12/19 晚首頁指標表**：v285（Sites 276）＋v286（Sites 277，hotfix38）已部署，私人 main = `fea50ba`。「約一個月前」6/6 恢復、10 年期那列出現。中繼 keyless 歷史改留 25 筆。日圓列仍是 FRED 週資料 12/11（ECB 有 12/18，站內選了 FRED 那筆），屬正常延遲。
