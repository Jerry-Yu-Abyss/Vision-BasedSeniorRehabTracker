# 建立多人 Codex 與 GitHub 協作流程：交接摘要

## 目標

使用者希望期末專題由多位組員使用 Codex 協作，GitHub 保存可依人員、聊天標題與主題查找的實際對話、摘要與工作紀錄，讓下一位組員的 Codex 能接手。組員名單、分工與截止日期目前未定。

## 完成項目

- 已實作：`tools/collab.py` 提供 new、import、append、finish、index、validate、context，以 Python 標準函式庫保存可見訊息及產生索引。
- 已實作：每份紀錄有獨立 ID、明確操作者、參與者、主題、標題、Issue／PR、前置 session、基準 commit、擷取來源及完整程度。原文與摘要分開保存。
- 已加入：AGENTS.md 開工閱讀順序、協作手冊、組員登錄格式、七類主題、Issue 表單、PR 範本及 GitHub Actions 驗證設定。
- 已在 GitHub 建立七張未指派的候選工作 Issues，涵蓋協作、需求、影像、紀錄、介面、整合測試與期末成果；入口見 `docs/collaboration/TASKS.md`。
- 本次只保存五則實際可見文字節錄，包含需求、對名單／分工／日期的提問與「未定」回覆。不是完整聊天備份；原始題目與回覆由目前可見內容手動複製，未重建缺少的對話。

## 決策與理由

- 已決定的流程：GitHub Issues 作為分工狀態來源，檔案只提供入口，避免兩份進度表不同步。正式負責人以 Assignee 為準。
- 已實作的交接方式：版本控制中的摘要與原文搭配 AGENTS.md；GitHub 不會自動讀取不同組員的本機 Codex 聊天，必須由每人主動保存／匯入。
- 完整程度預設 partial。complete 僅是操作者對全部可見文字的核對聲明，工具不能保證外部來源未漏訊息；附件與工具內容不包含。
- 人員未定，不從 Git author 或 GitHub 儲存庫帳號推斷本次人類操作者。本次分類使用 `unidentified`，並不表示已確認姓名或帳號。
- 尚未決定：應用程式架構、模型、技術框架、復健動作種類、組員與時程。Issues 中的模組工作是候選範圍，需由需求工作確認。

## 修改檔案

- `README.md`、`AGENTS.md`、`CONTRIBUTING.md`：專案入口、Codex 開工與 Git 協作規則。
- `docs/collaboration/{README.md,team.json,topics.json,TASKS.md}`：協作操作、分類與任務入口。
- `tools/collab.py`、`tests/test_collab.py`：保存、查找、驗證及隔離測試。
- `.github/ISSUE_TEMPLATE/`、`.github/pull_request_template.md`、`.github/workflows/collaboration.yml`：任務、審查與 CI。
- `.gitignore`、`docs/ai/INDEX.md` 及本 session 四個檔案：忽略本機暫存及保存真實需求節錄。

## 驗證結果

- 已執行 `python -m unittest discover -s tests -v`：18 項測試通過。涵蓋完整匯入交接、重複匯入、封存後修改拒絕、缺漏摘要、未知分類、越界 ID、原文一致性、完整程度矛盾、前置循環、UTF-8 與反引號等。
- 已實際建立本 session 並匯入五則可見文字；同時有隔離測試驗證 new→import→finish→index→validate→context。
- GitHub API 已回傳 Issues #1–#7 建立成功，無 Assignee 或 Milestone。
- 本摘要封存時尚未執行 GitHub Actions；本次 CI 設定只檢查協作工具及紀錄，不代表復健系統已完成或臨床有效。

## 未解問題

- 所有組員姓名／GitHub 帳號、實際開發分工與期末繳交日期未定；需在 [Issue #1](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/1) 確認。
- 尚未確認 MVP 與驗收條件，詳見 [Issue #2](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/2)。
- 尚未由其他組員實機完成一次 clone→保存→PR 的交接演練。
- 沒有跨帳號的自動對話蒐集或背景匯出；完整性需操作者核對。尚未建立 GitHub Projects 看板、Milestone 或強制分支保護。
- 既有文件處理腳本依賴的原始專題文件不在儲存庫中；目前沒有可執行的復健應用程式。

## 下一步

1. 確認名單後補登 team.json，並由維護者邀請 GitHub 協作者；每人使用自己的 ID。
2. 在 #1、#2 指派實際負責人，確認範圍、日期與驗收，再認領其他模組工作。
3. 下一位 Codex 先讀 AGENTS.md、目前 Issue、本摘要與程式現況；新建 session 並用 `--parent` 連接本 session，不續寫已封存的原文。
4. 每位組員實際演練保存對話與 PR 交接；課堂需要完整文字時逐則核對來源與擷取時間。任何刪節都保留說明。
