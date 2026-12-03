## 對應工作

Refs #請填寫實際的 Issue 編號

預設僅連結工作。只有整項 Issue 的驗收條件均已滿足，且本 PR 合併後應關閉該工作時，才改為 `Closes #實際編號`。B 的兩人部分成果各用 `Refs #3`，不要提前關閉共用任務。

負責人（GitHub 帳號）：

主題（collaboration／requirements／pose／records／ui／testing／report）：

## 工作結果

說明解決的問題、完成後的行為，以及尚未完成的部分。

## 驗證

填寫實際執行的命令或操作及結果；未執行請說明原因，不要將預期結果寫成通過。

```text
命令／操作：
實際結果：
```

## Codex 對話與交接

將以下路徑改成這次實際的 session 路徑並提供連結：

- 分類與來源：`docs/ai/sessions/<date>/<member>/<topic>/<id>/session.json`
- 實際訊息：`docs/ai/sessions/<date>/<member>/<topic>/<id>/messages.json`
- 可閱讀對話：`docs/ai/sessions/<date>/<member>/<topic>/<id>/transcript.md`
- 交接摘要：`docs/ai/sessions/<date>/<member>/<topic>/<id>/summary.md`

擷取範圍與缺漏：請列出全部相關 session 的起訖、銜接、complete／partial、缺漏原因與補交方式；應涵蓋本專案相關的全部使用者／Codex 可見文字訊息，包含進度與結尾回覆。摘要不能取代逐字訊息，必要刪節須說明。

AI 查核只讀必要摘要及限定檔案的 commit，不自行載入或搜尋 messages.json／transcript.md；原文完整性由組員核對，或由使用者明確指定片段查核。

下一位接手者應先處理：

## 提交前確認

- [ ] 修改符合本次範圍；對應 Issue 尚未完成的驗收條件與其他協作者工作已說明。
- [ ] 已確認使用 `Refs` 或 `Closes` 的意義；部分成果不會提前關閉共用 Issue。
- [ ] 已依 `codex.md` 使用中文人工 commit 訊息，並確認提交者為實際操作者。
- [ ] 已核對並保存全部專案相關使用者／Codex 可見文字訊息及交接摘要，隨本分支推送 GitHub；缺漏／刪節已標 partial 並說明補交方式。
- [ ] AI 未自行翻閱或搜尋歷史逐字稿；改動歷程以限定檔案的 Git commit 查核。
- [ ] 已執行 `python tools/collab.py index` 與 `python tools/collab.py validate`。
- [ ] 已填寫適合本次修改的驗證結果，或說明未執行原因。
- [ ] 提交的內容已移除帳密、token 與不應上傳的個人資料。
