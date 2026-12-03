# 組員協作方式

每項工作使用 GitHub Issue 分工，修改透過 Pull Request（PR）合併到 `master`。完整步驟與紀錄規格見 [協作指南](docs/collaboration/README.md)。

使用個人 Codex 前，先讀 [codex.md 開發規範](codex.md)。人工 commit 標題與正文使用繁體中文，格式為「類型：具體變更摘要（#Issue編號）」；GitHub 自動 merge 訊息可保留系統格式。

## 1. 選擇工作

從 [Issues](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues) 選擇或建立任務，確認目標、驗收條件與實際負責人。尚無組員名單的工作保持未指派，等待認領。任務進度集中更新在 Issue，不另維護一份任務狀態表。

## 2. 更新專案並建立分支

先確認 `git status` 沒有尚未處理的修改，再執行：

```powershell
git switch master
git pull --ff-only origin master
git switch -c feature/1-collaboration
```

分支格式是 `feature/<issue>-<slug>`；請將 `1` 與 `collaboration` 改成實際 Issue 編號與工作簡稱。每項工作使用自己的分支。

## 3. 讓 Codex 讀取交接並建立紀錄

請 Codex 先讀取根目錄 `AGENTS.md`、`codex.md`、本次 Issue、相關摘要與程式現況。可以先查主題脈絡：

```powershell
python tools/collab.py context --topic collaboration
python tools/collab.py new --member jerry-yu-abyss --topic collaboration --title "建立協作流程" --issue 1
```

請將帳號、主題、標題及 Issue 改成實際內容；組員必須先依協作指南登錄。主題可選 `collaboration`、`requirements`、`pose`、`records`、`ui`、`testing`、`report`。記下工具回傳的 `SESSION_ID`。

## 4. 保存實際對話與摘要

把本次實際的使用者與 Codex 可見訊息依序存成 UTF-8 文字檔，再逐則加入紀錄。以下的 `SESSION_ID` 與檔案路徑都必須替換：

```powershell
python tools/collab.py append SESSION_ID --role user --file user-message.txt
python tools/collab.py append SESSION_ID --role assistant --file assistant-message.txt
```

對話保存在 `docs/ai/sessions/<date>/<member>/<topic>/<id>/`，包含 `session.json`、`messages.json`、`transcript.md`、`summary.md`。只加入實際取得的訊息，不用摘要重建逐字稿；預設是部分可見訊息，缺漏須如實記錄。

在 `summary.md` 寫下完成事項、決策、修改檔案、實際驗證、阻礙與下一步。也可先準備 UTF-8 摘要檔再結束：

```powershell
python tools/collab.py finish SESSION_ID --summary-file handoff.txt
```

若已直接編輯 session 的 `summary.md`，使用 `python tools/collab.py finish SESSION_ID`。結束前必須保存實際人機訊息；摘要不能代替對話。

## 5. 驗證並提交

```powershell
python tools/collab.py index
python tools/collab.py validate
python -m unittest discover -s tests -v
git status
```

程式功能另執行適合該修改的測試。確認本次檔案內容，將需要提交的路徑逐一加入，再提交與推送：

```powershell
git add -- 本次修改的檔案路徑
git commit -m "文件：補充協作操作說明（#1）" -m "Refs #1"
git push -u origin HEAD
```

上述提交訊息只是範例，需換成自己的實際變更與 Issue；英文路徑及 `Refs` 關鍵字可保留原名。複雜修改另寫中文原因與驗證正文。

## 6. 建立 PR 與交接

在 GitHub 建立以 `master` 為目標的 PR，填寫範本、`Closes #實際編號`、驗證結果，以及本次 session 的四個檔案連結。請另一位組員檢查後再合併，並在 Issue 留下進度、阻礙或交接資訊。

合併上游變更時，保留不同 session 的紀錄；若產生索引衝突，先解決原始紀錄，再重新執行 `python tools/collab.py index` 產生索引，不手動拼接產生檔案。下一位組員更新專案後，從 Issue 與相關摘要接手。
