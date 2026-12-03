# 桌面開發工作台

本機 Tkinter GUI，同一程式內提供工作看板、分支追蹤、環境管理與連線設定。工作資料來自 GitHub，虛擬環境與模型保留在各組員自己的電腦。這是開發工具，尚未實作復健動作辨識應用程式。

## 啟動

安裝 Git 與含 Tcl/Tk 的 Python 3.10+，取得本專案完整 checkout 後，雙擊根目錄的 `start_workbench.cmd`。也可在專案目錄執行：

```powershell
python -m devworkbench
```

工作台自身只用 Python 標準函式庫，不需先下載大型模型或另裝 GUI 套件。用以下指令檢查 Python、Tk 與設定檔：

Windows 啟動器會優先使用 `.venvs/development`，再嘗試 PATH 中的 Python 與 `py -3`，確認版本及 Tkinter 可載入後才啟動。`.cmd` 檔需使用 CRLF 換行；專案的 `.gitattributes` 會在 Git checkout 時保留此格式。

```powershell
python -m devworkbench --check
```

若出現找不到 Tkinter，請使用含 Tcl/Tk 的 Python 安裝，或在現有 Python 發行版加入 Tcl/Tk。第一次從新電腦啟動時不會有已安裝環境；請至「環境管理」建立。

## GitHub 同步與登入

- 「同步 GitHub」重新取得 Issues、可指派人員、遠端分支與 PR；同步不會執行 `git pull` 或覆寫工作目錄。
- 公開儲存庫可不登入讀取。修改狀態、指派負責人與建立分支，需要具備權限的 GitHub 認證。
- 「連線設定」可使用現有 Git Credential Manager 登入，或輸入自己的 GitHub token。也可在啟動前設定 `GITHUB_TOKEN`。認證只在記憶體內使用，不會寫入快取或專案設定。
- Fine-grained token 請限定本儲存庫，至少需要 Contents 讀寫、Issues 讀寫，以及 Pull requests 讀取權限。具體可操作範圍仍以 GitHub 帳號與 token 權限為準。
- GitHub 連接器的登入不會自動交給本機桌面程式。若程式沒有可用認證，介面仍能讀取公開資料，寫入時會清楚提示。
- 上次同步時間代表實際取得遠端資料的時間；啟動時載入的舊快取、網路中斷或 API 限流會明確標示，不當成最新進度。
- GitHub 清單與單筆資料暫時不一致時，顯示「部分資料」與此次讀取時間；首次啟動也能看到已取得的任務。這不表示已完成完整同步，請稍後再次同步。

## 拖移分派與工作進度

工作看板分為「待辦、進行中、待審查、已完成」。拖移卡片到另一欄可修改進度，拖到可指派組員區可變更主要負責人。也可開啟卡片詳情，用下拉選單操作。

| 看板 | GitHub 紀錄 |
| --- | --- |
| 待辦 | Open Issue；使用 `workbench:todo` 狀態標籤 |
| 進行中 | Open Issue；使用 `workbench:in-progress` 標籤，先確保工作分支存在 |
| 待審查 | Open Issue；使用 `workbench:review` 標籤，先確保工作分支存在；PR 另外顯示 |
| 已完成 | Closed Issue；可重新開啟並移回其他欄 |

工具只管理自己的 `workbench:` 狀態標籤，保留其他既有標籤。修改前會檢查 Issue 更新時間；若有人同時修改，請同步最新狀態後再操作。網路或權限失敗時，不把畫面當成寫入成功。

組員顯示來自 GitHub 可指派名單及專案 `team.json`，尚未確認或不可指派的人不會被假造為可分派對象。完成數／工作數是 Issue 數量，不表示程式完成百分比或驗收結果。

## 每項工作使用分支

工作分支採 `feature/<Issue編號>-<簡稱>`。將任務移到「進行中／待審查」時，程式會先檢查對應遠端分支；沒有時從最新遠端主分支建立。也可在工作詳情建立分支。

「分支追蹤」顯示遠端分支、commit SHA、相關 Issue 與 PR。這是 GitHub 上的分支，不等於目前電腦已切換到該分支。本機工作目錄與目前分支會分開列出。

此頁的「提交分支圖」依真實 Git 父提交關係，繪製主線、分岔與合併。圓點是一個 commit，空心圓點是多父提交的合併點；旁邊標示 HEAD、本機分支與 origin 遠端追蹤分支。線條顏色用來區分圖中的路徑，不代表組員身分或完成百分比。

- 「讀取本機提交圖」：讀取目前 checkout 已知的歷史，預設最多 200 筆；未提交的修改不會出現在提交圖。
- 「更新遠端提交圖」：在背景執行 `git fetch origin` 再讀圖，不切換分支、不合併、不改動工作檔案。此功能使用本機 Git 認證；與 GitHub API 的 token 分開。網路失敗會保留可讀的本機歷史並提示。
- 點選提交圓點或文字，可在下方查看完整 SHA、父提交、作者、時間、分支標記與訊息；支援滑鼠捲動與上下鍵選擇。
- 圖底虛線表示父提交未包含在目前顯示範圍。淺層 clone 或 200 筆限制可能讓更早歷史未顯示。
- 原本的分支／Issue／負責人／PR 表格保留在「工作分支與 PR」頁籤。右上「同步 GitHub」更新此表格；提交圖以自己的兩個讀取／更新按鈕更新。

`origin/master` 是最後一次 fetch 得知的遠端主線，`master` 是本機分支；兩者位置不同時，表示本機主線未指向同一個提交。HEAD 表示目前 checkout，圖中分支標記指向同一節點時，表示它們目前是同一個版本。

使用「複製切換指令」後，先確認自己的未提交修改已妥善保存，再執行複製的 Git 指令。工作台不會自動 checkout、reset 或移除檔案。已有本機同名分支時使用 `git switch <分支名>`，勿重建同名分支。

PR 的 CI 檢查 `feature/<issue>-<slug>` 命名。這項檢查與 GUI 的分支流程不等於 GitHub 強制分支保護；若要禁止任何人直接 push 主分支，維護者還需在 GitHub 設定儲存庫 Ruleset／分支保護，並將檢查列為必要條件。

## 一鍵建立環境、安裝與下載

「環境管理」選擇環境名稱與設定組合，再執行建立／安裝。環境名稱只使用英數字、連字號與底線，不接受任意系統路徑。

| 組合 | 用途 | 技術決策狀態 |
| --- | --- | --- |
| base | 工作台與協作工具，只需 Python 標準函式庫 | 可直接使用 |
| documents | 既有 Word 文件處理所需的 python-docx | 選配，無法補回缺少的原始文件 |
| pose-cpu | MediaPipe、OpenCV 與 Pose Landmarker Lite | 原型選配，尚非正式模型選型 |

組合與固定套件版本在 `config/environments.json`。確認正式技術後，透過 PR 修改此檔，再在各組員電腦重新安裝；不將任何人的全域 Python 套件作為共同環境。

程式會建立獨立 venv，在該環境的 Python 執行 pip，下載可選模型並檢查大小及 SHA-256。失敗時保留紀錄並顯示錯誤，可修正網路／權限後重試；不會清除重建既有環境或覆寫已驗證的模型。安裝進度以實際階段與日誌呈現，沒有可用總量時不顯示虛構百分比。

環境頁面列出實際套件名稱／版本、Python 執行檔、venv 路徑、啟用指令及模型路徑／校驗狀態。重整後會重新查詢該 venv 的已安裝套件。檔案存在不代表套件能完成姿態推論；本次只驗證下載與環境管理。

## 本機檔案位置

所有路徑都位於目前 checkout，換電腦需要重新建立環境：

| 位置 | 內容 | 提交 Git |
| --- | --- | --- |
| `.venvs/<環境名>/` | 各個 venv、Python 與套件 | 否 |
| `.models/<模型ID>/` | 下載並驗證的模型 | 否 |
| `.workbench/` | GitHub 快取、環境紀錄與安裝結果 | 否 |
| `config/environments.json` | 團隊共用的安裝設定清單 | 是 |
| `docs/ai/` | 已主動保存的 Codex 對話與交接摘要 | 是 |

模型 URL 與預期雜湊固定在設定清單；工具不提供從介面任意執行 shell 命令或安裝至系統目錄的入口。調整設定清單等同修改開發依賴，應由組員在 PR 審閱。

## 驗證指令與限制

```powershell
python -m unittest discover -s tests -v
python tools/collab.py validate
python -m devworkbench --check
```

自動測試使用隔離的暫存目錄與模擬網路，不會變更正式 GitHub 任務。實際下載需網路；套件 wheel 是否支援目前作業系統／Python，以 PyPI 發佈內容及 pip 結果為準。工作台不代替 GitHub 審查、課堂驗收或臨床驗證，也不會自動擷取組員未匯入的 Codex 聊天。

參考：[Python venv](https://docs.python.org/3/library/venv.html)、[GitHub Git references](https://docs.github.com/en/rest/git/refs)、[GitHub Issue labels](https://docs.github.com/en/rest/issues/labels)、[Google Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker)、[MediaPipe 官方 PyPI](https://pypi.org/project/mediapipe/)。
