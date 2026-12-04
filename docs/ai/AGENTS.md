# 歷史對話封存資料

本目錄保留既有對話與交接摘要供組員查核，不再維護對話索引，也不要求新增 session。日常工作遵守根目錄 `AGENTS.md` 與 `codex.md`，只查目前 Issue、程式碼及相關檔案的 Git 修改紀錄。

- AI 不自行讀取、搜尋或載入歷史 `messages.json`、`transcript.md`、`summary.md` 或 session metadata；Git 舊版本與 PR diff 也適用。
- 只有本次使用者明確要求查核歷史資料時，才讀取指定範圍，不擴大到其他聊天。
- 工具可為既有封存資料的格式驗證讀取訊息檔，但不將原文輸出到模型上下文。
- 已封存歷史不靜默改寫，不以回想或摘要偽造原文，也不將既有 partial 改稱 complete。
