# 組員協作方式

每項工作使用 GitHub Issue 分工，修改透過 Pull Request（PR）合併到 `master`。完整步驟與紀錄規格見 [協作指南](docs/collaboration/README.md)。

使用個人 Codex 前，先讀 [codex.md 開發規範](codex.md)。人工 commit 標題與正文使用繁體中文，格式為「類型：具體變更摘要（#Issue編號）」；GitHub 自動 merge 訊息可保留系統格式。

操作約定：**保存 = commit push**，完成第 4、5 節並核對個人分支的遠端提交；**合併 = PR**，依第 6 節完成送審、驗證、Jerry 最終核准及合併。「保存」預設止於個人分支，建立 PR 尚不等於已合併。詳細範圍見 [Codex 操作約定](codex.md#保存與合併操作約定)。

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

## 3. 讓 Codex 查閱修改紀錄

請 Codex 先讀根目錄 `AGENTS.md`、`codex.md`、本次 Issue 與目前程式，再查相關檔案的 Git 歷程：

```powershell
git log -n 5 --oneline -- <檔案>
git show <commit SHA> -- <檔案>
git diff <舊commit> <新commit> -- <檔案>
```

不再讀取對話索引、歷史對話或交接摘要，也不要求建立 session 或保存聊天逐字稿。既有封存資料保留供人員查核，只有本次使用者明確指定範圍時才讀取。

## 4. 記錄修改目的與交接

在 commit、Issue 與 PR 說明變更、決策理由、實際驗證、阻礙與下一步。分清楚建議、已實作與已驗證；未跑的檢查不能寫成通過。

## 5. 驗證並提交

```powershell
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

在 GitHub 建立以 `master` 為目標的 PR，填寫範本、`Refs #實際編號`、驗證結果，以及相關 commit 與修改檔案連結。只有整項驗收已滿足、此 PR 合併後應關閉任務時才改用 `Closes #實際編號`；B 的部分成果維持 `Refs #3`。由 Jerry（Jerry-Yu-Abyss）最終核准後即可合併；其他組員審查依需要安排，並在 Issue 留下進度、阻礙或交接資訊。

合併上游變更時，先理解雙方修改，不覆寫其他人的工作。下一位組員更新專案後，從 Issue、PR、相關檔案的 Git 修改紀錄與目前程式碼接手。
