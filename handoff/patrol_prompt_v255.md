台股 Master Model 每日巡檢（精簡版，v255 部署後使用）
授權：擁有者 2026-10-26 21:25 授權每日 06:30／22:30 自動巡檢，只做 POST `/api/automation/refresh-all` 與 GET status／history；擁有者 2026-11-09 21:12 同意改成精簡版，節省額度。

0. 每個請求都帶 `User-Agent: TaiwanMasterModelPatrol/1.0 (owner-authorized patrol)` 和 `Accept: application/json`（2026-12-05：網站前面的 Cloudflare「瀏覽器完整性檢查」會擋程式庫預設的 User-Agent，回 403／error 1010 `browser_signature_banned`）。不要用程式庫預設的 User-Agent；遇到 1010 不要用同一個 User-Agent 重試。
1. POST `/api/automation/refresh-all?compact=1` 一次。回 202 就記下 runId；如果回應寫 `alreadyRunning: true`，就接續那個 runId，不另建 run。
2. 每 10 秒 GET `/api/automation/status?compact=1&batch=1`，直到回應有 `completedAt`。最多查 90 次。
   - 每次只看 `runId`、`status`、`checkpoint`、`completedAt`，不要分析其他內容（`batch` 欄位也不用看）。
   - `batch=1`（v260，擁有者 2026-11-25「額度用太快」）讓網站一次輪詢連做幾步，查詢次數會少很多；網站還沒部署 v260 時這個參數會被忽略，照舊一步一步跑。
   - 回 403、409、503 時（1010 例外，見第 0 點），等 10 秒再查；同一種錯誤連續 3 次就停止，照實記錄。403 時把回應裡的 `reason`、`startedAt`、`lastProgressAt` 原文抄進紀錄（v273 起，別的身分卡住超過 30 分鐘的巡檢，再送一次全站更新就會自動接手）。
3. 完成後 GET `/api/automation/history` 一次，確認第一筆的 runId、completedAt 和第 2 步相同。
4. 不要做：
   - 逐檔讀回、比對 Gate 格子、檢查分享設定、讀其他頁面；
   - 寫證據 JSON；
   - 修改任何程式、設定或排程。
5. 紀錄：只提交一次，寫到 `wcr0936531039-png/macro-relay-service` 的 `diagnostics/latest.md`。在最上面加 3 行，舊內容保留在下面：
   - `# 最新：MM/DD HH:MM 早巡檢｜晚巡檢 完成｜未完成｜Gate <summary.gateAuditCount>/<summary.gateAuditTotal>`
     （兩個數字都取自**最後一次 status?compact=1 回應**的 summary；history 的資料列本來就沒有 gateAuditTotal，不要從 history 讀。）
   - `runId <runId>｜completedAt <completedAt>｜查詢 <次數> 次｜relayImport <summary.relayImport.status>（<各組 id=狀態>）｜等待 <summary.waits.note>`
   - `異常：<problems 逐項列出；沒有就寫「無」>｜主結論變化：<summary.mainChanges 用「、」連接；空的就寫「無」>`
   （`summary.waits`、`summary.mainChanges` 是 v263 才有；網站還沒部署 v263 時照抄「未提供」。兩個都直接照抄，不要自己算或改寫。）
   未完成（超過次數或連續錯誤）時，第 3 行照實寫停在哪一步（checkpoint）和錯誤原文的前 100 字。
