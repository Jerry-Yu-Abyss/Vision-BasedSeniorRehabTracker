# 修正雙擊無法啟動

## 目標

修正使用者回報 start_workbench.cmd 雙擊無法開啟工作台。

## 完成項目

重現 cmd 將 LF 批次檔解析成破碎指令的錯誤。已改為 ASCII 內容與 CRLF 換行，新增 Git 屬性固定 checkout 格式。啟動器優先使用專案 development venv，再驗證 PATH Python 或 py 的版本及 Tkinter；可傳入 --check。

## 決策與理由

保留既有 Tkinter 程式與工作分支，修正實際批次入口。先前只驗證 Python 模組，漏測 Windows 批次入口；此次新增直接 cmd 執行的回歸測試。

## 修改檔案

start_workbench.cmd、.gitattributes、tests/test_workbench_launcher.py、docs/WORKBENCH.md，以及本次交接紀錄。

## 驗證結果

原檔 cmd 執行失敗，出現 evel、-3 等無法辨識指令。修正後 cmd --check 成功；中文及空白目錄、不同工作目錄啟動測試通過。全套 64 項測試通過。已經由 cmd 實際啟動 development venv 的 Python，確認其子程序出現「復健專題 · 開發工作台」視窗，且 launcher.stderr.log 無錯誤。

## 未解問題

遠端 CI 結果尚未在本次確認；本機 Windows 啟動驗證完成。操作者姓名仍未確認，使用 unidentified 保存節錄，並非完整對話。

## 下一步

使用者可直接重新雙擊 start_workbench.cmd。修正提交至 feature/8-development-workbench，併入原 PR #9，待審查後合併。
