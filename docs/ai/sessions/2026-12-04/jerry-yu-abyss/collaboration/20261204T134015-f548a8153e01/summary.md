# 提交並合併協作規範標題大小寫調整：交接摘要

## 目標

依使用者「commit merge」要求，將目前 AGENTS.md 與 codex.md 的標題大小寫調整提交、推送，透過 PR 合併至 master。

## 完成項目

已確認操作者：使用者回覆 Jerry，對應名冊 jerry-yu-abyss；本機 Git 提交設定為 Jerry-Yu-Abyss。
已核對：原工作區在 master，僅 AGENTS.md、codex.md 各一行標題將 Codex 改為 codex，沒有程式碼改動。
已實作：建立 feature/17-doc-title-case，保存本次目前取得的 6 則使用者／Codex 可見文字訊息。尚未提交、推送或合併，結果以後續工具回報為準。

## 決策與理由

使用者沒有指定 Issue；#12 經 GitHub API 回報已刪除，不能作為現有任務。Codex 依修改範圍選擇既有協作規範維護 #17 作為 Refs 追溯；這是本次操作選擇，不宣稱使用者指定 #17。#17 已關閉，沒有留言，負責人 Jerry-Yu-Abyss；本次不重開或改變其驗收狀態。
沿用專案 feature/<issue>-<slug> 與中文 commit 格式；合併操作已有使用者明確授權。只調整兩份文件標題，不更改規範內容、不重寫既有歷史。

## 修改檔案

AGENTS.md、codex.md；本 session 的 session.json、messages.json、transcript.md、summary.md；工具重新產生 docs/ai/INDEX.md。

## 驗證結果

已驗證：所用 Python 為專案 .venvs/rehab-dev/Scripts/python.exe，已核對 sys.executable。
已驗證：修改前工具 validate 通過 28 份紀錄；兩份規範文件的 git diff --check 通過。
本次為純文件修改，未在本機重跑 unittest 與工作台自檢。封存後執行 index、validate 與排除歷史訊息檔的 diff 檢查；PR 的 Windows／Ubuntu CI 結果待實際取得。

## 未解問題

partial：本段僅保存從「commit merge」起至「了解，目前沒有指定 Issue」進度為止，已取得的 6 則文字訊息。Jerry／無依互動表單的實際回答文字保存；未保存開場 AGENTS.md／environment_context 大段附加文字及互動表單問題介面，也未擷取本截止後的進度與最終回覆。未讀取歷史 messages.json／transcript.md，未以摘要補造原文。
缺漏由 Jerry 從本人可見聊天匯出後，另建 --parent 20261204T134015-f548a8153e01 session 補交；本紀錄維持 partial，不宣稱完整。

## 下一步

封存、產生索引及驗證，檢查並提交本次指定檔案，推送建立 PR；等 Windows／Ubuntu CI 成功後以預期 head SHA 合併，再將本機 master fast-forward 至 origin/master。合併失敗時如實回報原因，不繞過遠端規則。
