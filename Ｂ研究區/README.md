# Ｂ研究區

這裡放置組員與 Codex 協作的工作進度及研究檔案，方便組員追蹤自己的檔案。

## 對應工作與組員

B：根據輔助設計利用視覺辨識模型{捕捉復健動作}並且規範{輸出接口}使得數據資料可以有效輸出

組員：Jerry-Yu-Abyss（`jerry-yu-abyss`）、zion931029（`zion931029`），共同負責，不分主副。正式負責人、驗收條件及最新討論以 [Issue #3](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/issues/3) 為準；完整分工見[工作清單](../docs/collaboration/TASKS.md)。

本區可放：視覺辨識與動作捕捉研究、模型比較、輸出介面規格、合成範例及實驗結果。兩人的個別分工仍待確認。

## 檔案放置與追蹤方式

1. 將本區研究檔案放入此資料夾，可依自己的 member ID 建立個人子資料夾。
2. 檔名建議使用「日期_主題」，例如 `2026-12-04_研究筆記.md`；這是命名範例，尚未建立該研究內容。
3. 新增或更新檔案時，補上下面的檔案索引及工作進度，連結實際檔案與相關 commit、Issue 或 PR。
4. 進度分清楚「建議／已決定／已實作／已驗證」，驗證只填實際執行的結果；正式任務狀態仍更新於 Issue。
5. 依[協作手冊](../docs/collaboration/README.md)以 Git commit、Issue 與 PR 交接；Codex 直接查相關檔案的 Git 修改紀錄，不自行讀取歷史對話或摘要，也不要求新建 session。

儲存庫為公開資料，研究檔案須註明來源與可公開範圍，不放病患個資、帳密、模型快取或其他不應公開資料。

## 研究檔案索引

| 更新日期 | 操作者 member ID | 主題／檔案連結 | 用途與來源 |
| --- | --- | --- | --- |
| 2026-12-11 | `jerry-yu-abyss` | [B 階段模型選型與深度學習連結建議](2026-12-11_B階段模型選型與深度學習連結建議.md) | B 階段開工順序、MediaPipe Full 主模型與 RTMPose 對照、環境檢查與規則引擎、深度學習核心貢獻設計；建議性質，待確認 |
| 2026-12-11 | `jerry-yu-abyss` | [B 工作規劃](jerry-yu-abyss/2026-12-11_B工作規劃.md) | 依目前 A 需求安排介面、T1–T8 合成案例、三動作管線與 C 整合的交付順序；本次只規劃，個別分工尚未決定 |

## 工作進度

### 2026-12-11｜Jerry 的 B 工作規劃

- 操作者 member ID：`jerry-yu-abyss`
- 對應 Issue／PR：Issue #3；本次尚未建立 PR
- 階段：建議（規劃文件已完成，程式尚未實作）
- 本次完成：依主線 `dd3a2c7` 與目前 Issue／研究文件整理交付順序、T2／T8 介面語意、驗收方式、共享檔案邊界及待決事項
- 研究檔案：[B 工作規劃](jerry-yu-abyss/2026-12-11_B工作規劃.md)
- 工作分支：`feature/3-jerry-yu-abyss-b-work-plan`，已包含本次 fetch 取得的主線
- 驗證結果：文件內容、11 處本機相對連結及空白／差異檢查通過；未執行程式、模型或真人測試
- 問題／待確認：依 Jerry 本次指示暫不決定兩人個別分工；介面形式、A／C 確認、課程要求與正式期限仍待確認
- 下一步：確認交付邊界後，優先提供介面草案、T2／T8 合成資料與驗證器
- 相關 commit／PR：[既有需求 PR #33](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/pull/33)、[既有 B 建議 PR #34](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/pull/34)；本次提交紀錄見[規劃分支](https://github.com/Jerry-Yu-Abyss/Vision-BasedSeniorRehabTracker/commits/feature/3-jerry-yu-abyss-b-work-plan)

### 2026-12-11｜B 階段開工建議

- 操作者 member ID：`jerry-yu-abyss`
- 對應 Issue／PR（沒有則填無）：Issue #3
- 階段（建議／已決定／已實作／已驗證）：建議
- 本次完成：整理 B 階段順序、模型選型、環境識別、智慧建議與深度學習連結建議，供後續與 Codex 協作參考
- 研究檔案：[B 階段模型選型與深度學習連結建議](2026-12-11_B階段模型選型與深度學習連結建議.md)
- 驗證結果（未執行須註明）：未執行，僅文件整理
- 問題／待確認：課程專題要求、輸出介面約定、B 組分工、各門檻實測
- 下一步：與 C 組約定輸出介面並做 T2、T8 範例 JSON；確認兩人分工
- 相關 commit／PR：待補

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
