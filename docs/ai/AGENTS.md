# AI 歷程資料查閱限制

本目錄保存供組員查核的完整可見對話與精簡交接摘要；仍須遵守根目錄 `AGENTS.md` 及 `codex.md`。

- AI 日常只讀必要 `INDEX.md`、`session.json` metadata 與本次相關的精簡 `summary.md`，不要自動展開所有前置 session。
- 禁止 AI 在推理、開工、開發、交接或搜尋脈絡時，自行讀取、搜尋或載入任何歷史 `messages.json`／`transcript.md`；Git 舊版本與 PR diff 也適用。
- 程式／文件改動歷程直接查限定檔案的 Git commit，不以對話原文重建改動脈絡。
- 僅當本次使用者明確要求查核原文時，才讀指定 session 的必要片段，不順帶讀其他聊天。
- 工具為保存、產生逐字稿及格式驗證可讀寫訊息檔，但不得將原文輸出到模型上下文。保存所有專案相關可見訊息到 GitHub 的義務不受本查閱限制影響；不可藉此省略保存。
- 已封存歷史不靜默改寫；缺漏另建 session 並以 `--parent` 銜接，如實維持 partial，不用摘要偽造原文。
