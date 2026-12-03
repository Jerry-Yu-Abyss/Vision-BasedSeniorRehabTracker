# Git 提交分支圖

## 目標

依使用者提供的 Git graph 圖片，於 Tkinter GUI 呈現主線、分支、分岔及合併。逐字稿僅保存實際文字，附件不包含在文字紀錄。

## 完成項目

新增 read_history 與 layout_history，使用 git log 真實父提交建立提交圖；分支追蹤頁分成提交分支圖與既有工作分支／PR 表格。提供節點／線條、合併空心節點、HEAD／本機／origin 分支標記，點選可看完整 SHA、父提交、作者、時間與訊息，支援捲動與鍵盤選擇。

## 決策與理由

開發前確認 PR #9 已合併，從最新 origin/master 建立 feature/10-git-history-graph，關聯 Issue #10。提交圖從本機 Git DAG 產生，更新遠端按鈕只 fetch origin；不 checkout、pull 或修改工作檔案。GitHub API 同步與 Git 圖更新分開顯示，無網路時保留本機圖並提示。最多顯示 200 筆，淺層 clone／範圍外父提交明示限制。

## 修改檔案

devworkbench/git_history.py、devworkbench/history_view.py、devworkbench/gui.py、tests/test_git_history.py、tests/test_workbench_gui.py、README.md、docs/WORKBENCH.md、本次 session 與索引。

## 驗證結果

原有測試與新增真實 Git 儲存庫測試涵蓋合併雙父提交、分支分離、截斷、離線 fetch 失敗保留圖、成功 fetch 不修改工作檔案、非儲存庫錯誤。GUI 測試檢查節點、連線、refs、選取詳情與最小視窗可見性。實際 Windows 介面已呈現 PR #9 的 merge 與工作分支路徑；以專案真實歷史檢查圖形，沒有建立假任務或假提交作展示。

## 未解問題

遠端 CI 以新 PR 最新結果為準。本機 master 可能比 origin/master 舊，這是不同 ref 所指位置，不自動替使用者更新本機主線。圖中顏色代表路徑，不代表人員或工作完成百分比。操作者身分仍未明確，保存為 unidentified。

## 下一步

重新啟動工作台，開啟分支追蹤→提交分支圖。需要遠端最新歷史時按更新遠端提交圖，選取提交查看詳情。新工作關聯 #10，審查後再合併，不自動合併主線。
