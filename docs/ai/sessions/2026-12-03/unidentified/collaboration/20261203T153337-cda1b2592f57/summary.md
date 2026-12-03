# 個人 Codex 團隊開發規範

## 目標

新增使用者指定的 codex.md，規範各組員以個人 Codex 開發，人工 commit 使用中文，並提供其他協作建議。

## 完成項目

新增根目錄 codex.md，定義身分與責任、Issue／分支流程、中文 commit 類型與範例、驗證、環境與資料管理、對話交接、PR 審查及可複製開工提示。AGENTS.md 明確要求讀取 codex.md；README、CONTRIBUTING 與 PR 範本加入入口與一致的中文範例。

## 決策與理由

人工標題與正文以繁體中文為主，路徑、識別字與 Refs 等關鍵字保留原名；不回寫舊英文歷史，GitHub 自動 merge 訊息可保留。先採文件約定，不增加會阻擋既有提交的 hook／CI。新工作從 origin/master 建立 feature/12-codex-guidelines，與尚未合併的提交圖 PR 分開。

## 修改檔案

codex.md、AGENTS.md、README.md、CONTRIBUTING.md、.github/pull_request_template.md、本 session 及索引。

## 驗證結果

本次為文件修改；檢查 Markdown 相對連結、中文提交格式與入口一致性，執行紀錄格式驗證與 git diff --check。未更動執行程式，不另新增模仿文件內容的單元測試；遠端 CI 結果以 PR 最新 checks 為準。

## 未解問題

尚未設定中文 commit 的機械攔截器；文字規範不代表 GitHub 已強制限制。正式分工、模型與期末日期仍未定。操作者個人身分未確認，對話以 unidentified 保存節錄。

## 下一步

組員先讀 codex.md，開工時提供自己的 member ID 與 Issue，依規範使用中文人工 commit，提交 PR 並保存真實對話交接。需要自動 commit 檢查時另開 Issue，限定新提交並明列機器訊息例外。
