## 對應工作

Closes #請填寫實際的 Issue 編號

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

擷取範圍與缺漏：請說明是否僅保存部分可見訊息；摘要不能取代逐字訊息。

下一位接手者應先處理：

## 提交前確認

- [ ] 修改符合對應 Issue 的驗收條件；未完成部分已說明。
- [ ] 已依 `codex.md` 使用中文人工 commit 訊息，並確認提交者為實際操作者。
- [ ] 已保存實際使用者／Codex 可見訊息，並完成交接摘要。
- [ ] 已執行 `python tools/collab.py index` 與 `python tools/collab.py validate`。
- [ ] 已填寫適合本次修改的驗證結果，或說明未執行原因。
- [ ] 提交的內容已移除帳密、token 與不應上傳的個人資料。
