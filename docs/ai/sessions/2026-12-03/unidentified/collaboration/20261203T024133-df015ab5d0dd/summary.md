# Tkinter 工作看板與虛擬環境管理 GUI：交接摘要

## 目標

依使用者要求建立 GUI，呈現組員待辦、工作進度、拖移分派、GitHub 同步、工作分支與 PR；另外提供一鍵建立虛擬環境、下載套件／選配模型、顯示版本與路徑的介面。

## 完成項目

- 已實作 `python -m devworkbench` Tkinter 桌面程式及 Windows 雙擊啟動器 `start_workbench.cmd`；四個頁面為工作看板、分支追蹤、環境管理、連線設定。
- 工作看板讀 GitHub Issues 與可指派帳號，支援拖移狀態／分派與詳情選單替代，顯示組員 Issue 數量及工作分支／PR。公開讀取不須認證，寫入需有效帳號權限。
- 開始工作前先建立 `feature/<issue>-<slug>` 遠端分支；分支頁分開顯示遠端及本機分支，不執行自動 checkout／pull。CI 增加 PR 分支命名規則。
- GitHub 同步含分頁、快取、日期、衝突與失敗處理；對剛建立或更新而集合清單暫時落後的已知 Issue／分支，另查單筆核對，無法確認完整時標示 stale。
- 環境管理在 `.venvs/` 建立獨立環境，使用其中的 Python 執行 pip；列出實際套件版本、Python 與環境路徑，可複製啟用指令。
- `config/environments.json` 提供 base、documents、pose-cpu 選配方案；模型以 HTTPS、檔案大小、SHA-256、暫存檔與原子替換處理。已下載的套件／模型及快取不提交 Git。
- 實際建立 `development` 基礎環境與 `documents` 文件環境，成功安裝 python-docx 1.2.0 及依賴；Pose Landmarker Lite 模型檔已下載並驗證。尚未安裝完整 pose-cpu 方案或執行姿態推論。
- 已加入工作台手冊與自動測試，保留六則實際可見需求／澄清文字節錄；操作者身分仍未確認，以 unidentified 分類，未冒名為已登入的 GitHub 帳號本人。

## 決策與理由

- 使用者回覆 GUI 形式為「thinker」，本次明確說明將其理解為 Python Tkinter 並採桌面 GUI；不是雲端網站。本機程式適合管理各組員自己的 Python 環境。
- 使用者確認套件／模型尚未決定，所以 MediaPipe／OpenCV／Pose Landmarker Lite 僅為可編輯的原型選配，不表示專題正式技術選型或準確度驗收。
- GitHub 是工作狀態主要來源，使用受管理的 `workbench:` 標籤及 Issue closed 狀態；其他標籤保留。已確認帳號可指派，尚未加入的組員不假造為可用身分。
- GitHub token 僅記憶體保存，可由使用者選擇既有 Git Credential Manager，或個人 token；不沿用 Codex 連接器的憑證到程式設定。
- 操作在背景執行，Tk 元件由主執行緒更新。環境頁採左右兩欄，以便在 1200×760 視窗仍能閱讀套件／模型清單。
- 多位 Codex 子代理分別實作 GitHub、環境、GUI，另補 UI 測試及交互審查；主代理負責整合、真實操作驗證、文件與提交。

## 修改檔案

- `devworkbench/{__init__.py,__main__.py,gui.py,widgets.py,github_service.py,environment.py}`：啟動器、桌面頁面、GitHub 及環境管理。
- `config/environments.json`：固定套件版本及官方模型來源／大小／雜湊。
- `tests/test_workbench_{github,environment,gui}.py`：模擬網路與暫存環境測試，以及實際 Tk 元件測試。
- `start_workbench.cmd`、`docs/WORKBENCH.md`、`README.md`、`AGENTS.md`、`.gitignore` 與 `.github/workflows/collaboration.yml`：啟動操作、協作規則、忽略本機產物與 Windows／Linux CI。
- 本 session 的四個檔案與 `docs/ai/INDEX.md`：真實可見文字節錄、來源、分類與交接摘要。

## 驗證結果

- 封存後補記（2026-12-03）：新增首次無快取同步的驗證及修正。GitHub 清單尚未一致時仍呈現已取得的真實資料，以 partial 標記，區分此次讀取時間與上次完整同步時間；本機全套增為 62 項測試，全部通過。已建立 [PR #9](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/pull/9)，Issue #8 已移至待審查。此補記以獨立 Git commit 留痕。
- 本機已執行 `python -m unittest discover -s tests -v`：60 項通過、無 skip；包含原協作工具、GitHub 分頁／認證／衝突／部分寫入／索引延遲、隔離安裝、模型失敗與完整性、GUI 拖移路由與背景主執行緒回呼等。
- `python -m devworkbench --check` 通過；已驗證建立的 development venv 能載入 Tkinter。
- 已用真實 GitHub API 公開同步取得八項 Issue；使用本機 Git 認證成功驗證讀寫權限，建立／確認 `feature/8-development-workbench`，將本次 Issue #8 標記為進行中，沒有指派未確認組員。憑證未輸出或寫入檔案。
- 實際安裝文件方案並查詢 pip list：python-docx 1.2.0、lxml 6.2.1、typing_extensions 4.16.0；基礎環境僅 pip。
- 官方 Lite 模型為 5,777,746 bytes，SHA-256 `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a`；已由管理程式確認 verified。
- 使用 Windows Computer Use 實際檢查看板、分支與環境頁，確認版面可見、模型已下載狀態及完整檔案路徑欄位。UI 自動測試使用 fake services，沒有藉測試對正式 Issue 做虛構分派。
- `git diff --check` 通過；本次摘要封存時尚未執行遠端 CI。CI 已設定 Ubuntu／Windows；Linux 無顯示伺服器時 GUI 測試會明確 skip，其他測試照常執行。

## 未解問題

- 組員名單、正式分工與截止日期仍未定，詳見 #1。桌面程式只能分派 GitHub 實際可指派的帳號。
- GUI 初次啟動為公開唯讀；組員需要在連線頁使用自己的 Git 認證或有適當權限的 token，才能分派／改進度／建分支。
- 本工具建立遠端分支與 PR 命名檢查，不等於全域禁止直接 push 主分支；維護者尚未設定 GitHub 強制 Ruleset／分支保護。
- 尚未正式決定姿態模型、應用程式架構及 MVP；尚未安裝完整姿態方案、測試其依賴相容性或驗證模型推論與臨床效果。
- 新環境以目前執行工作台的 Python 作基礎；本工具不安裝新的 Python 發行版。環境與模型不跨電腦複製，應由各組員依設定重新建立。

## 下一步

1. 在本機雙擊 start_workbench.cmd 或執行 `python -m devworkbench`，用自己的 GitHub 認證登入後依 Issue 認領／分派工作。
2. 審查 feature/8-development-workbench 的 PR，確認 CI、操作及本機環境管理後再合併；保留 #1、#2 的名單與需求確認工作。
3. 確認正式套件與模型後透過 PR 更新 config/environments.json，於新命名 venv 安裝並留下推論驗證紀錄。
4. 下一位 Codex 先讀 AGENTS.md、本摘要與 Issue #8 最新狀態，再開新 session，以本 session 作為 --parent。不要把選配安裝當成復健系統完成。
