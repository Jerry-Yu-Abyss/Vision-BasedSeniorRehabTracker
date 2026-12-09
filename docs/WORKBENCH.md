# 桌面開發工作台

本機 Tkinter GUI，同一程式內提供「開始這次工作」、工作看板、分支追蹤、環境管理與連線設定。第一次安裝與取得專案見 [新手開始指南](GETTING_STARTED.md)。工作資料來自 GitHub，虛擬環境與模型保留在各組員自己的電腦。這是開發工具，尚未實作復健動作辨識應用程式。

首頁「第一次使用指南」會以預設瀏覽器開啟專案內的[互動 HTML 指南](GETTING_STARTED.html)，可離線逐步查看首次準備、協作開發、Git 推送與 PR 審查流程。頁面的推送／合併是教學模擬，實際操作仍由工作台產生提示後交給 Codex 執行。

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

## 開始這次工作：把操作交給 Codex 接續

啟動後先在首頁選擇自己的 member ID、實際 Issue 與本次環境。身分選單來自 `team.json`，不會根據 Windows 使用者、Git 作者或儲存庫擁有者猜測。任務以同步取得的 GitHub 資料為準；選取任務不會修改 Assignee。B 的兩位組員選同一張 #3，各用自己的身分與分支。

首頁可檢查本機分支、尚未提交修改與追蹤分支的上傳狀態，再產生四種完整提示：

| 我想做的事 | 提示交給 Codex 處理的範圍 |
| --- | --- |
| 我要開始 | 核對規範與最新 Issue，保護既有修改，準備個人分支及環境，再執行本次工作 |
| 繼續上次工作 | 查相關檔案的 Git 修改紀錄，核對目前程式，再接續未完成部分 |
| 幫我執行與測試 | 使用所選環境的 Python 完整路徑，依實際修改執行檢查並如實回報 |
| 交給同學審查 | 核對變更、測試、Git 修改紀錄與限制，整理 commit／推送／PR；部分成果使用 `Refs` |

產生提示後貼到本專案的 Codex 聊天即可。工作台只準備提示與本機工作狀態，不會自動呼叫 AI、建立 PR、推送或宣稱測試已通過。GitHub API 登入與本機 Git 認證分開；需要登入時使用自己的帳號，不把 token 貼進聊天。

準備本機個人分支會先檢查目前目錄及未提交修改，再於背景更新遠端資料，切換既有個人分支或從 `origin/master` 建立。工作目錄有尚未保存的修改時會拒絕切換；請把訊息交給 Codex，先辨識與妥善保存本次及其他人的工作。此流程不會 reset、stash 或刪除工作檔案，也不把既有個人分支強制移到新主線。

所選環境若尚未建立或無效，先至「環境管理」建立／修復，再產生需要環境的提示。提示採 `.venvs/<環境名>/` 內已驗證的 Python 絕對路徑，安裝、執行與測試都使用同一個直譯器；不必先複製啟用指令。未選環境時，Codex 仍需先確認所需環境，不能把全域 Python 當成已準備好的專案環境。

選擇資料只保存在本機 `.workbench/workflow.json`，內容為 member、Issue 與環境名稱，不含憑證、不提交 Git。首頁的本機狀態依檢查時已知的 Git 資料呈現；遠端是否有新版本須在更新遠端後確認。

## GitHub 同步與登入

- 「同步 GitHub」重新取得 Issues、可指派人員、遠端分支與 PR；同步不會執行 `git pull` 或覆寫工作目錄。
- 公開儲存庫可不登入讀取。修改狀態、指派負責人與建立分支，需要具備權限的 GitHub 認證。
- 「連線設定」可使用現有 Git Credential Manager 登入，或輸入自己的 GitHub token。也可在啟動前設定 `GITHUB_TOKEN`。認證只在記憶體內使用，不會寫入快取或專案設定。
- Fine-grained token 請限定本儲存庫，至少需要 Contents 讀寫、Issues 讀寫，以及 Pull requests 讀取權限。具體可操作範圍仍以 GitHub 帳號與 token 權限為準。
- GitHub 連接器的登入不會自動交給本機桌面程式。若程式沒有可用認證，介面仍能讀取公開資料，寫入時會清楚提示。
- 上次同步時間代表實際取得遠端資料的時間；啟動時載入的舊快取、網路中斷或 API 限流會明確標示，不當成最新進度。
- GitHub 清單與單筆資料暫時不一致時，顯示「部分資料」與此次讀取時間；首次啟動也能看到已取得的任務。這不表示已完成完整同步，請稍後再次同步。

## 拖移分派與工作進度

工作看板分為「待辦、進行中、等待審查、已完成」。可在前三欄間拖移更新進度，拖到可指派組員區可變更負責人，也可用詳情選單操作。現有拖移與詳情指派使用單人選擇，會取代原有 Assignee 名單；B 的兩位共同負責人應在 GitHub 同時設定，再同步工作台顯示，避免透過單人指派覆蓋。「已完成」呈現 GitHub 已關閉的 Issue，不接受拖入來關閉任務；應在驗收、審查及合併完成後同步結果。移到等待審查只更新進度，實際 PR 是否存在仍要另外核對。

| 看板 | GitHub 紀錄 |
| --- | --- |
| 待辦 | Open Issue；使用 `workbench:todo` 狀態標籤 |
| 進行中 | Open Issue；使用 `workbench:in-progress` 標籤，先確保登入者的個人工作分支存在 |
| 等待審查 | Open Issue；使用 `workbench:review` 標籤，先確保登入者的個人工作分支存在；PR 另外顯示 |
| 已完成 | 呈現 GitHub 上的 Closed Issue；工作台不以狀態操作關閉 Issue，也不把 Closed 自動當成已驗收證據 |

工具只管理自己的 `workbench:` 狀態標籤，保留其他既有標籤。修改前會檢查 Issue 更新時間；若有人同時修改，請同步最新狀態後再操作。網路或權限失敗時，不把畫面當成寫入成功。

組員顯示來自 GitHub 可指派名單及專案 `team.json`，尚未確認或不可指派的人不會被假造為可分派對象。完成數／工作數是 Issue 數量，不表示程式完成百分比或驗收結果。

## 每項工作使用分支

工作分支採 `feature/<Issue編號>-<簡稱>`。工作台預設以目前已認證的 GitHub 帳號建立 `feature/<Issue編號>-<本人帳號小寫>`；不使用 Issue 負責人代替實際操作者。將任務移到「進行中／等待審查」時，會確認登入者自己的遠端分支，沒有時從最新遠端主分支建立；已有別人的同 Issue 分支也不會直接沿用。B 兩人共用 #3，各自建立個人分支與 PR，保留共同 Issue 的兩位 Assignee。

「分支追蹤」顯示遠端分支、commit SHA、相關 Issue 與 PR。這是 GitHub 上的分支，不等於目前電腦已切換到該分支。本機工作目錄與目前分支會分開列出。

此頁的「提交分支圖」依真實 Git 父提交關係，繪製主線、分岔與合併。圓點是一個 commit，空心圓點是多父提交的合併點；旁邊標示 HEAD、本機分支與 origin 遠端追蹤分支。線條顏色用來區分圖中的路徑，不代表組員身分或完成百分比。

- 「讀取本機提交圖」：讀取目前 checkout 已知的歷史，預設最多 200 筆；未提交的修改不會出現在提交圖。
- 「更新遠端提交圖」：在背景執行 `git fetch origin` 再讀圖，不切換分支、不合併、不改動工作檔案。此功能使用本機 Git 認證；與 GitHub API 的 token 分開。網路失敗會保留可讀的本機歷史並提示。
- 點選提交圓點或文字，可在下方查看完整 SHA、父提交、作者、時間、分支標記與訊息；支援滑鼠捲動與上下鍵選擇。
- 圖底虛線表示父提交未包含在目前顯示範圍。淺層 clone 或 200 筆限制可能讓更早歷史未顯示。
- 原本的分支／Issue／負責人／PR 表格保留在「工作分支與 PR」頁籤。右上「同步 GitHub」更新此表格；提交圖以自己的兩個讀取／更新按鈕更新。

`origin/master` 是最後一次 fetch 得知的遠端主線，`master` 是本機分支；兩者位置不同時，表示本機主線未指向同一個提交。HEAD 表示目前 checkout，圖中分支標記指向同一節點時，表示它們目前是同一個版本。

分支頁保留「複製切換指令」作為進階入口；不熟終端機時，可改用首頁準備本機個人分支，或把完整提示交給 Codex。分支頁單純複製指令不會切換本機；已有同名本機分支時應切換既有分支，勿重建。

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
| `.workbench/` | GitHub 快取、環境紀錄、安裝結果與本次工作選擇 | 否 |
| `config/environments.json` | 團隊共用的安裝設定清單 | 是 |
| `docs/ai/` | 既有對話與交接摘要封存，日常改查 Git 修改紀錄 | 是 |

模型 URL 與預期雜湊固定在設定清單；工具不提供從介面任意執行 shell 命令或安裝至系統目錄的入口。調整設定清單等同修改開發依賴，應由組員在 PR 審閱。

## 驗證指令與限制

```powershell
python -m unittest discover -s tests -v
python tools/collab.py validate
python -m devworkbench --check
```

自動測試使用隔離的暫存目錄與模擬網路，不會變更正式 GitHub 任務。實際下載需網路；套件 wheel 是否支援目前作業系統／Python，以 PyPI 發佈內容及 pip 結果為準。工作台不代替 GitHub 審查、課堂驗收或臨床驗證，也不會自動擷取組員未匯入的 Codex 聊天。

參考：[Python venv](https://docs.python.org/3/library/venv.html)、[GitHub Git references](https://docs.github.com/en/rest/git/refs)、[GitHub Issue labels](https://docs.github.com/en/rest/issues/labels)、[Google Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker)、[MediaPipe 官方 PyPI](https://pypi.org/project/mediapipe/)。
