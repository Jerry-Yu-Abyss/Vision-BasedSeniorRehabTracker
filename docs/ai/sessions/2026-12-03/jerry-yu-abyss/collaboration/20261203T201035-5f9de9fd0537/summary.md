# 完整保存專案對話並限制 AI 查閱逐字稿：交接摘要

## 目標

依使用者要求，完整保存組員與 Codex 的專案相關可見文字對話並上傳 GitHub；AI 一般推理與開發不翻閱歷史逐字稿，改動歷程直接查限定檔案的 Git commit。本次操作者自述「jerry」，對應名冊 jerry-yu-abyss；使用者未指定 Issue，因此建立協作規範維護 Issue #17，不更動 A／B／C 工作包。

## 完成項目

已實作：同步各開工入口、保存手冊與 PR 範本，明列完整保存、原文順序、進度與結尾回覆、分段銜接、缺漏補交及必要刪節規則；新增 docs/ai/AGENTS.md 限制逐字稿查閱。context 與產生索引加入相同提示。新增測試確認 context 僅讀 metadata、不載入訊息或摘要全文。

已保存：本聊天從「什麼樣的對話會被記錄?」起，截至本次匯出截止時已發生的使用者／Codex 可見文字，包括工具呈現的提問與操作者回覆。透過 Codex 聊天工具取得文字，檢查 turn／item 分頁並排除工具、推理、系統資料；未將匯出原文列印到模型上下文。本紀錄不涵蓋擷取截止後才出現的回覆，也不代表已取得其他組員的歷史。

## 決策與理由

已決定：專案相關聊天必須完整保存，含無程式修改的問答；摘要只供快速接手。AI 日常僅讀必要索引與相關精簡摘要，查改動用 git log／git show 限定程式或文件，不以 Git 舊版本繞過逐字稿限制。只有使用者明確要求查核原文時才讀指定片段。工具可為保存及格式驗證讀寫原文，但不輸出到開發上下文。

已決定：不重寫既有 partial；無法取得或須刪節時維持 partial、列明範圍與補交方式。完整程度仍以實際擷取範圍為準，不因規範要求完整就虛報。此為團隊操作規範，未新增檔案權限或背景攔截器。

## 修改檔案

AGENTS.md、codex.md、README.md、CONTRIBUTING.md、docs/collaboration/README.md、.github/pull_request_template.md、docs/ai/AGENTS.md、tools/collab.py、tests/test_collab.py、docs/ai/INDEX.md 與本 session 的四個檔案。

## 驗證結果

已驗證：python -m unittest discover -s tests -v，72 項通過；python tools/collab.py index、python tools/collab.py validate（12 份紀錄）、python -m devworkbench --check、git diff --check 均成功。檢查 7 份指引文件的 19 個相對連結均存在；context 實際輸出包含查閱限制且只列摘要入口。未驗證全員聊天完整性，未驗證復健辨識或臨床效果；遠端 CI 以 PR checks 為準。

## 未解問題

其他組員帳號／電腦上的完整歷史尚未提供，無法代為取得，現有 partial 仍待各組員從本人可見聊天補交。目前保存流程仍需主動匯出或複製及提交推送，沒有背景自動擷取、跨帳號同步或 AI 讀檔強制攔截。擷取截止後的可見回覆（含本次最終交付訊息）尚未發生／納入，應在後續補交，不能預寫成已發生原文。

## 下一步

推送 feature/17-full-chat-archive 並建立對應 PR，由組員審查後合併；A／B／C 維持原工作包。各組員依手冊匯出完整專案相關可見聊天，核對最後一則回覆及缺漏，用新 session／--parent 補交並推送。本次截止後的回覆同樣以後續 session 銜接，不靜默改寫封存紀錄。
