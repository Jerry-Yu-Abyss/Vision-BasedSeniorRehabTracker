# 改善自然語言工作導引與個人開發流程：交接摘要

## 目標

依本聊天前次新手評估建議修改協作系統，讓不熟 GitHub、終端機與套件管理的同學可透過自然語言接續開工、環境、測試與送審。沿用本聊天已確認操作者 jerry（jerry-yu-abyss）；使用者表示無對應 Issue，不新增第四張任務卡。

## 完成項目

已實作：預設「開始這次工作」首頁，明確選擇 member ID、Issue 與環境；顯示任務完整名稱，提供首次指南、背景本機狀態檢查及個人本機分支準備。四個入口產生開始／接續／測試／送審提示，供貼給 Codex 執行。

已實作：本機選擇僅存 .workbench/workflow.json；提示帶專案絕對路徑、身分、Issue、個人分支及已驗證的 .venvs/ Python 完整路徑。環境頁可直接交給首頁使用。保護登入身分不一致、改選任務／環境及切換登入後的舊提示；分支準備途中改選會明示原先任務。

已實作：GUI 與服務層拒絕直接標 done 關閉 Issue，既有 GitHub Closed 仍可顯示並註明驗收需另核對。預設遠端分支依實際登入者帳號；同 Issue 兩人各自確認自己的分支，不改 Assignee。PR 範本與操作規範預設 Refs，整項驗收後才 Closes。

已實作：新手指南、工作台手冊、README、AGENTS.md、codex.md 與 CONTRIBUTING.md 同步。沒有新增 AI 呼叫、自動 PR／推送或聊天背景擷取，也沒有改動 A／B／C 工作包原名、人選或技術決策。

## 決策與理由

使用現有工作台與工具串接自然語言提示，不另做聊天引擎。網路、Git、環境查核均由背景工作執行，Tk 僅主執行緒更新。準備分支遇到未提交變更、分離 HEAD、錯誤 Git 根目錄或錯誤 upstream 時拒絕；不 reset、stash 或清除檔案。新個人本機分支從 origin/master 建立且 --no-track，避免誤追蹤主線。

本機狀態明示依上次取得的追蹤資料判斷，不把快取一致視為即時遠端已上傳。首頁上次選擇只是偏好，不是身分鑑證。完整對話保存維持現有義務；可用工具僅用於保存目前聊天，無法取得時標 partial，禁止拿摘要重建原文。

依模組分工由三位子代理處理 GitHub 服務、工作導引後端與文件；主代理整合 GUI、規範及驗證，另請服務子代理只讀審查整合。已修正審查發現的切換登入仍可複製舊提示，以及分支準備途中改選任務的狀態歧義。

## 修改檔案

新增 devworkbench/workflow.py、devworkbench/workflow_view.py、tests/test_workflow.py、docs/GETTING_STARTED.md。更新 devworkbench/gui.py、devworkbench/github_service.py、tests/test_workbench_gui.py、tests/test_workbench_github.py、README.md、docs/WORKBENCH.md、AGENTS.md、codex.md、CONTRIBUTING.md、.github/pull_request_template.md，以及本 session 四個檔案與 docs/ai/INDEX.md。前次評估紀錄保持不變。

## 驗證結果

已驗證：python -m unittest discover -s tests -v，共 97 項，96 項通過，1 項因 Windows 缺少建立符號連結權限明確略過；未移除該測試。最後一處提示文字位置調整後，13 項 GUI 測試重新通過。python -m devworkbench --check 通過（Python 3.13.5／Tk 8.6）；22 個文件相對連結存在；git diff --check 通過。

已驗證：隔離暫存 Git 儲存庫測試未提交變更保護、兩人個人分支、遠端分支追蹤與未上傳狀態；模擬 GitHub 測試 done 零請求拒絕、明確登入帳號與同 Issue 分支隔離；GUI 測試提示過期、身分不一致、環境銜接及背景工作主執行緒回呼。

已使用 computer-use 技能實際開啟新版工作台，檢查首頁、四入口與環境頁；實際讀出 development/documents 本機環境，點「交給 Codex 使用」回首頁可帶入 development。未在正式儲存庫執行分支切換、寫入任務、套件安裝或模型推論；沒有宣稱臨床效果或新手試用成功率。遠端 CI 未執行，本機紀錄另以 index／validate 核對。

## 未解問題

本次無對應 Issue。查詢歷史工作台 #8 回傳 410（已刪除），其討論回傳 404，未假裝取得現行任務或負責人；未建立額外工作卡。延用目前 feature/17-full-chat-archive checkout，保留前次評估的未提交檔案；程式修改尚未 commit、push 或建立 PR，未冒用已刪除 Issue 作為本次驗收。需由操作者確認合適的維護追溯方式後再提交，不能以此紀錄 ready 宣稱已送審。

擷取為 partial：由目前聊天可見訊息工具保存本次「根據上述建議修改系統」起至「修改與檢查已完成」進度回覆止的實際文字。前次評估的結尾原文另建「補存新手視角評估的結尾回覆」session 保存，避免把較早訊息附加在本次新訊息之後而破壞順序。排除工具輸出、附件、系統／開發者指令與不可見推理；未宣稱包含全部外部附加環境指引或其他聊天。擷取截止後的最終回覆尚未發生，需另建 parent session 補交；前次紀錄維持 partial 不回寫。

## 下一步

組員重新開啟 start_workbench.cmd 使用首頁與新手指南，並由未參與建置的同學實際試用「開始 → 修改 → 測試 → 送審」。登入／授權仍由本人操作。操作者核對原文與公開範圍，補交本次封存後的最後回覆；確認維護 Issue／追溯方式後，依中文 commit 與工作分支規範提交推送、送 PR，等待另一位組員審查及 Windows／Ubuntu CI。不得因本機測試通過而直接合併或關閉 A／B／C 任務。
