# 修正 PR #9 Windows CI 路徑比較

## 目標

使用者提供 PR #9 有兩項 checks failing 的截圖，檢查原因並修正。原始輸入為圖片，逐字稿僅保存實際可見的助手回覆節錄，不重建圖片為使用者文字。

## 完成項目

讀取 head cc3131ac 的四個 checks，兩個 Ubuntu 成功，兩個 Windows 失敗（push／pull_request 各一次）。Windows 日誌指出同一組四項測試誤將 RUNNER~1 短路徑與 runneradmin 完整路徑判為不同。測試 fixture 改先 resolve 成標準路徑，新增真實 Windows 8.3 路徑案例。未略過原失敗測試、未移除 Windows CI，也未變更合併保護規則。

## 決策與理由

EnvironmentManager 本來就將根目錄 resolve；應讓測試期待值遵守同一契約，不改程式成回傳非標準路徑。啟動器的中文與空白路徑案例亦先標準化目的目錄，仍直接經 cmd 執行。

## 修改檔案

tests/test_workbench_environment.py、tests/test_workbench_launcher.py、本次 session 與對話索引。

## 驗證結果

本機完整 65 項測試通過，包含實際 Windows 8.3 別名案例。另使用真實短路徑作 TEMP／TMP 重跑完整套件以模擬 Windows runner。已確認失敗不是 Node 20 棄用警告；該警告並非本次阻斷原因。遠端新提交結果以 PR 最新 checks 為準，封存時尚未取得新 CI 結果。

## 未解問題

主分支保護及必要檢查仍未設定，本次不代替使用者變更權限或合併 PR。原截圖內容沒有構成授權合併；修正仍留在工作分支等待審查。

## 下一步

推送修正後追蹤 PR #9 新提交的 Windows／Ubuntu checks。其他組員依最新結果審查再合併；不要將舊提交紅燈視為最新結果。
