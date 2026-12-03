# 高齡者復健動作紀錄與建議系統

期末專題：探討以攝影機與人體姿態分析，輔助復健動作紀錄、歷次追蹤與資訊彙整。現有成果是研究背景文件；復健應用程式、技術選型與測試尚未完成。

## 桌面開發工作台（Tkinter）

雙擊 `start_workbench.cmd`，或執行 `python -m devworkbench`。

- 工作看板：同步 GitHub Issues，拖移更新狀態與分派組員，追蹤對應工作分支和 PR。
- 分支追蹤：提供真實 Git 提交分支圖，可看主線、分岔與合併；另保留分支／PR 表格。開始工作前先建立 `feature/<issue>-<slug>`。
- 環境管理：一鍵建立獨立 venv、安裝選定清單及下載可選模型，查看套件版本與實際路徑。
- 連線設定：使用本機 Git 認證或僅在記憶體保存的 token；公開讀取不需登入。

工作台本身使用 Python 標準函式庫與 Tkinter。操作、認證權限、資料位置及選配模型見 [工作台手冊](docs/WORKBENCH.md)。

## 多人與 Codex 協作

| 需求 | 專案入口 |
| --- | --- |
| 個人 Codex 開發規範與中文 commit 格式 | [codex.md](codex.md) |
| 組員名單與對話人員分類 | [team.json](docs/collaboration/team.json)；每份紀錄明列操作者與參與者 |
| 對話框標題與主題分類 | [topics.json](docs/collaboration/topics.json)；標題可用中文，主題使用固定代碼 |
| 實際人機對話、摘要與前後交接 | [對話索引](docs/ai/INDEX.md) |
| 讓下一位組員的 Codex 找到歷程 | [AGENTS.md](AGENTS.md) 與 `context` 指令 |
| 工作分配、負責人、驗收與 PR | [GitHub Issues](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues) |
| 首次設定、保存對話與操作範例 | [協作手冊](docs/collaboration/README.md) |
| 分支、提交與 Code Review | [CONTRIBUTING.md](CONTRIBUTING.md) |

目前已登錄 GitHub 帳號 Jerry-Yu-Abyss、zion931029、Jiuwoa；各工作席位的人選與期末繳交日期尚未確定。Issues 已依三個工作包整理為待認領任務；技術與 MVP 細節由情境研究確認。

工作清單只保留 [A／B／C 三項工作](docs/collaboration/TASKS.md)，名稱依使用者原文完整保留：

- A（1 人）：[研究第一線復健師的工作情境給出可行的{輔助功能設計}並定義{系統成功準則}](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/2)
- B（2 人）：[根據輔助設計利用視覺辨識模型{捕捉復健動作}並且規範{輸出接口}使得數據資料可以有效輸出](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/3)
- C（1 人）：[設計{GUI來接入模型} 並且考慮復健師的{工作情境設計適合的UI/UX}](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5)

團隊共四人，第四位的 GitHub 帳號待補；各席人選與期限待確認。B 兩人共用一張卡，各自使用個人分支及 PR。

## 組員開始工作的方式

1. 安裝 Git、Python 3.10+ 與 Codex；使用各自的 GitHub 帳號，並由維護者加入儲存庫協作者。
2. Clone 專案，在 Codex 開啟本專案資料夾。
3. 於 Issues 認領一項工作，提供自己的 member ID 與 Issue 編號給 Codex。
4. 使用下面的提示開始；完成後把交接紀錄與修改一起送 PR。

```text
請先讀 AGENTS.md、codex.md、README.md 和 docs/ai/INDEX.md。
我是 <team.json 中自己的 member ID>，要處理 Issue #<編號>。
請讀這個 Issue 與相關摘要，確認程式現況，告訴我接續哪個 session，
並依協作手冊保存本次實際可見對話、決策、驗證和下一步。
```

這是跨電腦、跨 Codex 聊天的檔案交接流程。對話需主動保存或匯入，GitHub 不會自動讀取每位組員的本機聊天。`AGENTS.md` 提供開工指引，實際歷程以已同步到 Git 的檔案為準。

## 驗證協作工具

```text
python -m unittest discover -s tests -v
python tools/collab.py index
python tools/collab.py validate
```

不需 API key 或額外 Python 套件。這些檢查驗證紀錄格式及工具行為，並不驗證 AI 回答或研究結論正確性。

## 現有資料

- [研究背景論文標註版（15 篇）](紙本文件/第7組_高齡者復健動作紀錄與建議系統_研究背景論文標註版_15篇.docx)
- `.codex-research/annotate_background.py`：既有文件處理腳本，依賴 python-docx 與原始專題文件；原始檔目前不在儲存庫內，因此不是可直接重跑的應用程式。

儲存庫目前公開，保存對話前請移除不應公開的資訊並註明刪節。本專題尚未取得辨識準確度或臨床有效性的驗證結果。
