# 修正 Windows CI 工作導引路徑比對：交接摘要

## 目標

接續使用者已授權的 README 更新與 merge，修正 PR #19 Windows CI 的短路徑比較誤判。沿用操作者 jerry-yu-abyss；Refs #17 僅作既有協作維護追溯，不更動 A／B／C。

## 完成項目

已將 tests/test_workflow.py 的隔離暫存根目錄以 Path.resolve() 正規化，與 WorkflowManager 的完整路徑一致；保留全部測試與兩平台 CI，不更改應用程式行為。

## 決策與理由

首次 push CI：Ubuntu 通過；Windows 的 test_all_prompts_protect_work_identity_archive_and_issue_scope 四個意圖子案例失敗。日誌顯示 runner 的 TEMP 為 RUNNER~1 短路徑，提示正確使用 runneradmin 完整路徑。修正測試根目錄，避免將同一目錄當成不同路徑，不移除測試或關閉作業系統檢查。

## 修改檔案

tests/test_workflow.py、本 session 四檔及 docs/ai/INDEX.md；中文修正 commit 說明放在不提交的 .collab-local/。

## 驗證結果

修正後本機完整 97 項測試：96 項通過，1 項因 Windows 缺少符號連結建立權限明確略過。git diff --check 與紀錄 index／validate 於提交前執行；修正 commit 的 Windows／Ubuntu CI 待推送後查核，不預寫成功。首次失敗證據：https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/actions/runs/47115708262 。

## 未解問題

此 session 為 partial，僅保存前次封存後「已建立 PR #19」起的 CI 進度回覆原文；工具只為保存取得目前聊天文字，不輸出原文作開發脈絡。之後的 CI 結果、合併與最終回覆需用後續 parent session 補交。本紀錄封存時尚未合併 PR，不冒稱已完成。

## 下一步

追加中文修正 commit 並推送同一 PR，等待修正版本兩平台 CI 全部成功，再依使用者指示合併。以 PR／merge SHA 留下完成證據，後續新增的可見文字另建 parent session 補交。
