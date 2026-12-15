# Ｃ研究區

這裡放置組員與 Codex 協作的工作進度及研究檔案，方便組員追蹤自己的檔案。

## 對應工作與組員

C：設計{GUI來接入模型} 並且考慮復健師的{工作情境設計適合的UI/UX}

組員：Willy-fox0405（member ID：`willy-fox0405`）。正式負責人、驗收條件及最新討論以 [Issue #5](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5) 為準；完整分工見[工作清單](../docs/collaboration/TASKS.md)。

本區可放：復健業務 GUI、工作情境與 UI/UX 研究、畫面草稿、操作流程、模型串接說明及使用回饋。

## 檔案放置與追蹤方式

1. 將本區研究檔案放入此資料夾，可依自己的 member ID 建立個人子資料夾。
2. 檔名建議使用「日期_主題」，例如 `2026-12-04_研究筆記.md`；這是命名範例，尚未建立該研究內容。
3. 新增或更新檔案時，補上下面的檔案索引及工作進度，連結實際檔案與相關 commit、Issue 或 PR。
4. 進度分清楚「建議／已決定／已實作／已驗證」，驗證只填實際執行的結果；正式任務狀態仍更新於 Issue。
5. 依[協作手冊](../docs/collaboration/README.md)以 Git commit、Issue 與 PR 交接；Codex 直接查相關檔案的 Git 修改紀錄，不自行讀取歷史對話或摘要，也不要求新建 session。

儲存庫為公開資料，研究檔案須註明來源與可公開範圍，不放病患個資、帳密、模型快取或其他不應公開資料。

## 研究檔案索引

研究檔案依下表追蹤；各次驗證的範圍與限制見對應文件。

| 更新日期 | 操作者 member ID | 主題／檔案連結 | 用途與來源 |
| --- | --- | --- | --- |
| 2026-12-16 | `jerry-yu-abyss` | [影片分析視窗風格統一](jerry-yu-abyss/2026-12-16_影片分析視窗風格統一.md) | Issue #5；三種動作影片視窗統一 Camo 樣式、完整預覽與固定操作區 |
| 2026-12-16 | `jerry-yu-abyss` | [Camo 預覽裁切修正與回歸](jerry-yu-abyss/2026-12-16_Camo預覽裁切修正與回歸.md) | Issue #5；修復既有基準失敗，調整即時預覽與設定配置並記錄回歸證據 |
| 2026-12-14 | `willy-fox0405` | [復健紀錄介面流程與實作](2026-12-14_C復健紀錄介面流程與實作.md) | Issue #5；依本機 B `0.2.0-draft` 草案整理操作流程、狀態呈現與尚待確認項目 |

## 工作進度

### 2026-12-16｜影片分析視窗風格統一

- 操作者：`jerry-yu-abyss`；[Issue #5](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5)，分支 `feature/5-jerry-yu-abyss-gui`，本次程式與驗證紀錄隨同一提交保存，未合併主線。
- 已實作並以合成畫面檢查新版三動作影片視窗；全套 281 項中 280 通過、1 項因 Windows 權限略過。詳見[驗證與限制](jerry-yu-abyss/2026-12-16_影片分析視窗風格統一.md)。
- 下一步：重新啟動程式使用新版，收集實際操作回饋；未變更正式分工或宣稱 Issue 整體完成。

### 2026-12-16｜Camo 預覽裁切修正

- 操作者 member ID：`jerry-yu-abyss`；沿用 Willy 的既有成果，本次未變更正式分工。
- 對應 Issue：[Issue #5](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5)；分支 `feature/5-jerry-yu-abyss-gui`，本次程式與回歸紀錄隨同一提交保存，尚未建立本次 PR。
- 階段：本次版面已實作並以合成畫面驗證；完整回歸 278 項中 277 通過、1 項因 Windows 權限略過，既有兩項失敗已修復。固定影片角度／事件一致，同環境原版重測 13.62 FPS、修正版 13.67 FPS；驗證內容及限制見 [Camo 預覽裁切修正與回歸](jerry-yu-abyss/2026-12-16_Camo預覽裁切修正與回歸.md)。
- 本次完成：獨立可縮放預覽、可捲設定與固定底部操作；另依 Jerry 要求修復小螢幕明細及環境清單的兩項既有失敗。
- 下一步：以真實 Camo 裝置核對實際使用；正式 UI/UX 與 Issue #5 驗收仍待完成。

### 2026-12-14｜復健紀錄 GUI／UI/UX 初步實作

- 操作者 member ID：`willy-fox0405`（GitHub：`Willy-fox0405`）
- 對應 Issue／PR：[Issue #5](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/5)、[PR #40（草稿）](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/pull/40)
- 階段：已實作（未完成驗收）
- 本次完成：將開始頁整理為建立場次、人工準備核對、選擇分析來源的步驟；影片與即時鏡頭均使用逐分鐘下拉選單所選紀錄時間；準備項目改為核取方塊（打勾＝已核對）；未完成核對時不開放分析；切換動作／側別會重設核對；延長即時鏡頭與影片按鈕，並調整全域字級與控制項留白。
- 研究檔案：[復健紀錄介面流程與實作](2026-12-14_C復健紀錄介面流程與實作.md)
- 驗證結果：已開啟程式目視檢查開始頁；`git diff --check` 通過；未執行自動化／真人測試與復健師試讀。
- 問題／待確認：B 的 `0.2.0-draft` 尚待雙方確認；人工準備核對沒有契約欄位，故只在本次畫面使用且不保存。
- 下一步：確認 A 的準備與成功準則、B 的穩定介面及真實輸出，再依 T1–T8 完成情境檢查與需求代表試讀。
- 相關 commit／PR：[4f295f3](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/commit/4f295f3) 已推送至 `feature/5-willy-fox0405-gui`；[PR #40（草稿）](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/pull/40)。

本表記錄工作過程，任務是否完成仍以 Issue 驗收為準。每次更新可複製以下格式追加，保留前次紀錄。

```markdown
### YYYY-MM-DD｜主題

- 操作者 member ID：
- 對應 Issue／PR（沒有則填無）：
- 階段（建議／已決定／已實作／已驗證）：
- 本次完成：
- 研究檔案：[檔案名稱](實際相對路徑)
- 驗證結果（未執行須註明）：
- 問題／待確認：
- 下一步：
- 相關 commit／PR：[修改紀錄](實際 commit 或 PR 網址)
```

[返回專案首頁](../README.md) · [Codex 共用開發規範](../codex.md)
