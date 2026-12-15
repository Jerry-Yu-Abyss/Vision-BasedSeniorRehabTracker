# 高齡者復健動作紀錄與建議系統

期末專題：探討以攝影機與人體姿態分析，輔助復健動作紀錄、歷次追蹤與資訊彙整。目前已有研究背景文件、開發協作工作台，以及伸膝、屈伸肘、軀幹側彎的影片分析與 Camo 即時鏡頭原型。正式技術選型及跨影片準確度驗證尚未完成。

## 不熟 Git 或終端機，從這裡開始

| 目前情況 | 接下來怎麼做 |
| --- | --- |
| 第一次加入、尚未下載專案 | 開啟 [新手開始指南](docs/GETTING_STARTED.md)，把首次準備提示貼給 Codex，依需要由本人完成安裝與登入。 |
| 已有本機專案，要開始或繼續工作 | 雙擊根目錄的 `start_workbench.cmd`，在首頁選自己的 member ID、Issue 與環境。 |
| 想執行測試或交給同學審查 | 使用首頁四個入口產生完整提示，按「複製提示，貼給 Codex」，交由本專案聊天接續處理。 |

四個入口分別是「我要開始」「繼續上次工作」「幫我執行與測試」「交給同學審查」。產生提示只準備文字，實際分支、環境、測試及 PR 需由 Codex 執行並回報結果；工作台不會自動呼叫 AI、擷取聊天、推送或合併。

套件已安裝卻找不到時，在「環境管理」選環境並按「交給 Codex 使用」，讓提示帶入經驗證的 Python 完整路徑。遇到未提交修改、登入身分不同或環境無效，先把訊息交給 Codex 處理，不自行刪除檔案或重抓專案。

「同步 GitHub」更新工作台資料，不等於更新本機程式；「已產生提示」「本機已修改」「已推送」「已建立 PR」「已合併」是不同階段，請依實際結果核對。工作台的 GitHub 登入與 Codex 連接器、本機 Git 認證也分開管理。

與 Codex 的操作約定：**「保存 = commit push」**，將本次修改提交並推送到個人工作分支；**「合併 = PR」**，經驗證並由 Jerry 最終核准後合併到 `master`。建立 PR 表示已送審，PR 合併成功才算進入主線。詳細完成判準見 [Codex 操作約定](codex.md#保存與合併操作約定)。

## 桌面開發工作台（Tkinter）

第一次加入請先看 [新手開始指南](docs/GETTING_STARTED.md)。已取得專案的組員，雙擊 `start_workbench.cmd`，或執行 `python -m devworkbench`。

- 開始這次工作：選擇自己的身分、任務與環境，查看本機狀態，產生開工／繼續／測試／送審的 Codex 提示，並在背景準備本機個人分支。
- 工作看板：同步 GitHub Issues，拖移更新待辦／進行中／等待審查與分派組員，追蹤個人工作分支和 PR；已完成欄呈現 GitHub 已關閉的任務，不能用拖移代替驗收與合併。
- 分支追蹤：提供真實 Git 提交分支圖，可看主線、分岔與合併；另保留分支／PR 表格。開始工作前先建立 `feature/<issue>-<slug>`。
- 環境管理：一鍵建立獨立 venv、安裝選定清單及下載可選模型，查看套件版本與實際路徑。
- 連線設定：使用本機 Git 認證或僅在記憶體保存的 token；公開讀取不需登入。

工作台本身使用 Python 標準函式庫與 Tkinter。操作、認證權限、資料位置及選配模型見 [工作台手冊](docs/WORKBENCH.md)。

## 復健紀錄與 Camo 即時原型

雙擊 `start_records.cmd`，或使用 `.venvs/rehab-dev/Scripts/python.exe -m rehab_records gui`。在練習準備頁選擇伸膝並核對準備項目，或從紀錄頁按「Camo 即時伸膝…」，接入手機畫面、姿態骨架與既有伸膝計次。即時視窗可按「開啟 Camo Studio」啟動 Windows 已安裝的 Camo，再於手機完成連線、核對 Camo 預覽後按「開始即時分析」。本機測得 Camo 為鏡頭索引 1、MSMF 後端，其他電腦須核對裝置索引。

### HTML／PyWebView 視覺試作

此試作使用 HTML、CSS、JavaScript 呈現「開始記錄」「紀錄小結」「跨日趨勢」三個頁籤，配色採柔和療癒風；場次驗證、分析器呼叫、紀錄讀寫仍由 Python 執行。雙擊 `start_records_web.cmd`，或以安裝了 `rehab-web` 套件組的 Python 執行 `python -m rehab_records web`。Windows 需具備 Microsoft Edge WebView2 Runtime。

Web 版的場次資料與人工核對完成後，可直接選擇 Camo 即時或影片分析；個案、動作、側別與時間會帶入既有 Python 分析模組，分析器的攝影機預覽、影片選擇及逐格同步回看視窗目前仍由 Tkinter 呈現，尚未完成所有視窗的 HTML 化。分析結束後，Web 版會重新載入本機紀錄。原有 `start_records.cmd` 仍可啟動完整 Tkinter 版本。

在練習準備頁選擇「坐姿單側屈伸肘」，可由「使用屈伸肘影片…」選擇本機檔案，或按「Camo 即時屈伸肘…」接入手機即時畫面；皆須先選擇本人活動側並核對側拍。分析用同側肩、肘、腕的影像內角，依達標維持與伸回計次，影片模式並可同步回看及匯出逐幀證據。

選擇「坐姿軀幹側彎」後可按「使用軀幹側彎影片…」或「Camo 即時軀幹側彎…」。請用單人坐姿正面取景，確認雙肩、雙髖可見及鏡像狀態。可分別設定左右目標角度，側彎達標維持並穩定回正後計次，左右次數分別列入紀錄；影片模式可逐幀回看。

Camo 正常停止後可將小結加入記憶體，再由紀錄頁匯出 JSON。取消、斷線或錯誤不加入本場次，既有資料保留。完整操作、實測與限制見 [Camo 即時鏡頭試用](Ｂ研究區/jerry-yu-abyss/2026-12-12_Camo即時鏡頭試用.md)。

準備頁預設「自動判讀」：受試者準備僅檢查「椅子與坐姿」一項。按「開啟鏡頭，自動檢查」後，程式在背景啟動 Camo，YOLO 僅辨識椅子，並在同頁持續更新椅子與坐姿狀態，不需結束檢查或按採用。先在工作台下載 `yolo-preparation` 清單中的模型；手機配對仍由本人完成。影像條件穩定後，由復健師人工確認坐穩與椅面支撐，再按「復健師開始訓練」，程式釋放準備鏡頭後接續既有伸膝分析。未知、失聯或超過 2 秒的舊影像不能沿用為準備完成；也可切換人工檢核。所選側姿態採唯一椅子關聯、局部裁切與原圖座標換算，預覽只畫所選側。此階段自動準備只接伸膝，操作與限制見 [YOLO 準備檢查](Ｂ研究區/jerry-yu-abyss/2026-12-12_YOLO準備檢查.md)。

## 多人與 Codex 協作

| 需求 | 專案入口 |
| --- | --- |
| 個人 Codex 開發規範與中文 commit 格式 | [codex.md](codex.md) |
| 組員名單與身分核對 | [team.json](docs/collaboration/team.json) |
| 修改歷程與交接 | 相關檔案的 Git commit、Issue 與 PR |
| 讓下一位組員的 Codex 找到歷程 | [AGENTS.md](AGENTS.md) 與限定檔案的 `git log`／`git show` |
| 工作分配、負責人、驗收與 PR | [GitHub Issues](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues) |
| 首次設定、修改追溯與操作範例 | [協作手冊](docs/collaboration/README.md) |
| 分支、提交與 Code Review | [CONTRIBUTING.md](CONTRIBUTING.md) |

目前已登錄 GitHub 帳號 Jerry-Yu-Abyss、zion931029、Jiuwoa、Willy-fox0405。依使用者於 2026-12-04 指定，A 由 Jiuwoa、B 由 zion931029 與 Jerry-Yu-Abyss、C 由 Willy-fox0405 負責；正式 Assignee 見 Issues。期末繳交日期尚未確認；技術與 MVP 細節由情境研究確認。

工作清單只保留 [A／B／C 三項工作](docs/collaboration/TASKS.md)，名稱依使用者原文完整保留：

- A（1 人）：[研究第一線復健師的工作情境給出可行的{輔助功能設計}並定義{系統成功準則}](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/2)
- B（2 人）：[根據輔助設計利用視覺辨識模型{捕捉復健動作}並且規範{輸出接口}使得數據資料可以有效輸出](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/3)
- C（1 人）：[設計{GUI來接入模型} 並且考慮復健師的{工作情境設計適合的UI/UX}](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5)

團隊共四人，GitHub 帳號均已登錄。B 由 Jerry-Yu-Abyss 與 zion931029 共同負責，不分主副，兩人均列為 Assignee、共用一張卡，各自使用個人分支及 PR；動作捕捉與輸出介面的個別分工、期限仍待確認。

## 組員研究區與檔案追蹤

這三個資料夾放置組員與 Codex 協作的工作進度及研究檔案，方便組員追蹤自己的檔案。進入各區的 README 可查看用途、檔案索引與進度記錄方式。

| 研究區 | 組員 | 對應工作 |
| --- | --- | --- |
| [Ａ研究區](Ａ研究區/README.md) | Jiuwoa | A（#2） |
| [Ｂ研究區](Ｂ研究區/README.md) | Jerry-Yu-Abyss、zion931029 | B（#3，共同負責，不分主副） |
| [Ｃ研究區](Ｃ研究區/README.md) | Willy-fox0405 | C（#5） |

研究檔案放在對應研究區，可依 member ID 建立個人子資料夾；更新時在該區 README 加入日期、操作者、檔案連結、實際進度及下一步。正式任務狀態與負責人仍以 GitHub Issues 為準，研究區連結相關 commit、Issue 或 PR，依[協作手冊](docs/collaboration/README.md)透過 Git 修改紀錄交接。

## 組員開始工作的方式

1. 第一次使用依 [新手開始指南](docs/GETTING_STARTED.md) 安裝工具、登入自己的帳號並取得專案；已有本機專案就直接開啟該資料夾。
2. 雙擊 `start_workbench.cmd`，在「開始這次工作」選擇自己的 member ID、實際 Issue 與要使用的環境。任務人選仍以 GitHub 正式指派為準，選擇任務不會自動認領。
3. 使用首頁的開工、繼續、測試或送審入口，將產生的完整提示貼給 Codex。準備分支會保護尚未提交的修改；若被擋下，把錯誤交給 Codex 協助處理。
4. Codex 依規範執行並回報實際結果；完成修改後送 PR，經驗收、Jerry 最終核准與合併才結束任務。

不使用工作台時，也可貼下面的提示開始：

```text
請先讀 AGENTS.md、codex.md、README.md 和 docs/collaboration/README.md。
我是 <team.json 中自己的 member ID>，要處理 Issue #<編號>。
請讀這個 Issue 並確認程式現況，只查相關檔案的 Git 修改紀錄。
不要自行讀取歷史對話或交接摘要，不用新建對話 session。
請透過 commit、Issue 與 PR 記錄修改目的、實際驗證、限制與下一步。
```

Codex 接手時直接查相關檔案的 Git 修改紀錄，配合目前 Issue、PR 與程式碼確認進度。不再要求建立對話 session 或上傳聊天逐字稿；既有封存資料保留供人員查核，AI 不自行載入。操作與限制見 [協作手冊](docs/collaboration/README.md)。

## 驗證協作工具與工作台

```text
python -m unittest discover -s tests -v
python tools/collab.py validate
python -m devworkbench --check
git diff --check
```

不需 API key 或額外 Python 套件。這些檢查驗證紀錄格式及工具行為，並不驗證 AI 回答或研究結論正確性。

## 現有資料

- [研究背景論文標註版（15 篇）](紙本文件/第7組_高齡者復健動作紀錄與建議系統_研究背景論文標註版_15篇.docx)
- `.codex-research/annotate_background.py`：既有文件處理腳本，依賴 python-docx 與原始專題文件；原始檔目前不在儲存庫內，因此不是可直接重跑的應用程式。

儲存庫目前公開，提交前請移除不應公開的資訊。本專題尚未取得辨識準確度或臨床有效性的驗證結果。
