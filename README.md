# Scheduler｜中央排程器

GitHub 是原始碼管理端，Google Apps Script（GAS）是正式排程執行端。原始碼以使用者提供的既有中央排程器為基準，未改動其排程邏輯。

## 每日排程（台灣時間）

| 時段 | 工商時報 | FRT |
|---|---|---|
| 06:00 | 啟動 | 啟動 |
| 11:30 | — | 啟動 |
| 17:30 | — | 啟動 |

FR（FoodRadar 台北內測版）已停止全部自動排程，FRT 維持原有三個時段。

GAS 每天只有三個定時觸發器，無全天輪詢。原有執行鎖、防重複、重試、Google Sheet 紀錄和觸發失敗 Email 保留。GitHub 部署 workflow 僅在程式變更或手動執行時啟動，沒有 CRON。

## 檔案

- `gas/Code.gs`：正式排程器原始碼。
- `scripts/deploy_gas.py`：透過 Apps Script API 同步至原有專案，先讀取完整線上檔案、唯一辨識排程器、保留其他程式及 manifest，更新後再回讀驗證。
- `.github/workflows/deploy-gas.yml`：main 有關變更時檢查及部署；首次需啟用授權。

## 首次授權（沿用既有 clasp / gh，只需一個 Secret）

Scheduler 保持 public。憑證只存 GitHub Actions Secrets，不得提交到 Git、貼進聊天或印入日誌。請限制 main 的寫入權限。

在已登入 clasp 和 gh 的 Windows 電腦執行：

```powershell
Get-Content -Raw "$HOME/.clasprc.json" | gh secret set GAS_CLASPRC_JSON -R lab-google/Scheduler
```

請確認 clasp 登入帳號可編輯原中央排程器，且 gh 帳號有 Scheduler 的 Secrets 管理權。若尚未登入才需執行 `clasp login`、`gh auth login`，並確認 [Google Apps Script API](https://script.google.com/home/usersettings) 已啟用。

Script ID 已設定在 workflow（為專案識別碼，不是授權密鑰）。不需另外設定 Secret 或啟用變數。設定 Secret 本身不會觸發 workflow；之後 main 的相關程式碼變更會自動同步。也可在 [Actions](https://github.com/lab-google/Scheduler/actions) 手動執行唯讀檢查，確認權限與版本，再勾選寫入進行同步。授權過期或撤銷時更新同一個 Secret 即可。

## 日常維護

在 GitHub 更新排程程式，由部署流程同步至既有 GAS 專案的 HEAD。部署會嘗試呼叫 `repairNoonTrigger`，由該函式確認或更換 FRT 中午觸發器。如果 Apps Script 執行 API 無法呼叫，原觸發器擁有者的早上或傍晚排程執行時會自動更新，也可以用該帳號在 GAS 編輯器直接執行 `repairNoonTrigger`。此操作只更新該帳號的中午觸發器，並不補發 FRT。GAS 的 `nearMinute(30)` 目標為 11:30，實際執行可能在前後 15 分鐘內。若未來新增 Google OAuth scope、修改入口或調整其他排程時段，需檢查授權及對應觸發器。

目前狀態：原始碼已匯入，正式 GAS 尚待首次 OAuth 授權及部署回讀驗證。

官方文件：[Apps Script API 授權](https://developers.google.com/apps-script/api/how-tos/enable)｜[更新專案內容](https://developers.google.com/apps-script/api/reference/rest/v1/projects/updateContent)
