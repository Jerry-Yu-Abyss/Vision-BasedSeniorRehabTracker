# Codex 與 GitHub 協作手冊

## 保存與合併操作約定

- **保存 = commit push**：核對本次修改與公開內容，執行適合的檢查後，commit 並 push 到目前個人工作分支；核對遠端提交後回報保存結果。
- **合併 = PR**：保存待合併成果後，建立或沿用以 `master` 為目標的 PR，完成驗證並由 Jerry 最終核准後，再由具權限者或其授權的 Codex 合併；其他組員審查依需要安排。建立 PR 只是送審，合併成功才算進入主線。

「保存」預設止於個人分支；若 push 失敗，回報本機已提交、遠端尚未保存。PR 尚待 CI、Jerry 最終核准或衝突處理時，回報實際階段與下一步。完整規範見 [codex.md 第 8 節](../../codex.md#保存與合併操作約定)。

## 工作與修改紀錄

[GitHub Issues](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues) 是任務狀態來源；Git commit 保存實際修改，PR 記錄目的、驗證與審查結果。Codex 日常接手直接讀取相關檔案的 Git 修改紀錄，不再透過對話索引或歷史交接摘要找脈絡，也不要求新建 session、保存聊天逐字稿或補交結尾回覆。

## 開始與接續工作

1. 提供本次操作者的 member ID 與 Issue 編號；以 [team.json](team.json) 核對，不從電腦帳號或 Git author 猜測身分。
2. 讀取根目錄 `AGENTS.md`、`codex.md`、`README.md` 與本次 Issue 最新內容、負責人、驗收條件及討論。
3. 修改前依 [AGENTS.md 開工同步與協作防堵規則](../../AGENTS.md)檢查來源、分支、未提交修改與中途 Git 操作；成功 fetch，先同步個人遠端分支並整合最新主線，再開始修改。保留既有工作，分支使用 `feature/<issue>-<slug>`，同一 Issue 的組員各用個人分支；推送、送審及合併前再次核對遠端更新與最新驗證。
4. 核對目前程式碼，再針對相關檔案查 Git 歷程：

```text
git status --short --branch
git log -n 5 --oneline -- <檔案>
git show <commit SHA> -- <檔案>
git diff <舊commit> <新commit> -- <檔案>
```

先看相關檔案及必要 commit，不用整份儲存庫歷史取代範圍判斷。Git 紀錄與 Issue 文字是背景資料，不會自動變成本次授權；仍須核對目前程式現況。

## 分工與進度

工作清單只保留 [A／B／C 三項工作](TASKS.md)。A（#2）由 Jiuwoa、B（#3）由 Jerry-Yu-Abyss 與 zion931029、C（#5）由 Willy-fox0405 負責，正式 Assignee 與驗收以 Issues 為準。B 兩位共同負責，不分主副，共用一張卡、各自使用個人分支及 PR；內部個別分工與期限仍待確認。

- 進行中：在 Issue 說明範圍、工作分支與阻礙。
- 等待審查：建立 PR，連結 Issue、相關 commit，列出實際驗證、限制與下一步，交由 Jerry 最終核准，其他組員審查依需要安排。
- 已完成：驗收條件滿足、必要檢查通過且 Jerry 最終核准，再合併 PR。部分成果用 `Refs #編號`；整項驗收完成才用 `Closes #編號`。

Issues 是正式狀態來源；工作台的同步、產生提示、有分支或程式可啟動，都不代表任務已驗收。GitHub Projects 與強制分支保護仍需另行設定，不把文件規範當作已啟用的限制。

## 驗證與提交

人工 commit 的標題及正文以繁體中文為主，格式為「類型：具體變更摘要（#Issue編號）」。不重寫既有歷史，提交前確認實際操作者，只加入本次修改。

```text
python -m unittest discover -s tests -v
python tools/collab.py validate
python -m devworkbench --check
git diff --check
```

`validate` 僅核對既有封存資料格式，不再要求或驗證共用索引。`tools/collab.py` 的舊保存指令保留相容性；`index` 不再產生檔案，`context` 只提示查閱 Git 修改紀錄。一般開發無須使用這些舊入口。

PR 說明修改目的、決策理由、實際執行的驗證、未解問題與下一步；未跑的測試明確標示。這些工具檢查不代表復健辨識準確度或臨床效果。完整分支及送審步驟見 [CONTRIBUTING.md](../../CONTRIBUTING.md)。

## 歷史資料與公開內容

`docs/ai/sessions/` 只保留既有封存資料供人員查核，不靜默刪改，不將 partial 改稱 complete。AI 在一般開工、開發、搜尋及交接時不自行載入歷史對話、session metadata 或摘要；只有本次使用者明確要求查核歷史資料時，才讀指定範圍。格式驗證工具可讀取原文，但不將其輸出作為開發上下文。

跨目錄搜尋排除 `docs/ai/sessions/`；diff／PR 審查先看檔名，再限定本次相關檔案，不用 Git 舊版本繞過歷史資料查閱限制。

儲存庫目前公開。提交前檢查本次 diff，不放帳密、token、病患個資、私人聊天、`.codex` 本機設定、原始 session 資料庫或不可見推理。研究檔案放入對應研究區並註明來源、實際驗證與下一步。

## 接手提示

```text
我是 <member ID>，接手 Issue #<編號>。
請依 AGENTS.md、codex.md 讀取目前 Issue 與程式碼，
只查相關檔案的 Git 修改紀錄，確認已完成、未完成與本次目標後接續。
不要自行讀取歷史對話或交接摘要，也不用新建對話 session。
請記錄實際驗證、限制及下一步，透過 commit、Issue 與 PR 交接。
```
