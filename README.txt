餐飲競業薪資監測中心｜GitHub Pages 部署修正版
1. 解壓縮 ZIP，使用 GitHub Desktop 將所有檔案（含 .github）放入 main 分支的 repository 根目錄，Commit、Push。
2. GitHub repository Settings > Pages > Source 選 GitHub Actions（不是 Deploy from a branch）。
3. Actions > Monitor and deploy Pages > Run workflow > main。成功後 Settings > Pages > Visit site。
4. 每日 UTC 00:00（台灣08:00）檢查既有公開來源，可能延遲。工作流程直接重新部署 Pages，不依賴 bot commit 觸發第二次部署。
5. 來源監測只偵測內容變化，不自動核准薪資或發現新職缺。資料審核仍需人工。網站資料為先前版本130筆，未重新逐筆核實。
6. 本機瀏覽器儲存，無登入或雲端同步；勿輸入公司機密或個資。跨裝置使用 JSON 備份。Excel 原生匯入未實作。
驗收：JS/Python 語法檢查通過。此環境瀏覽器導航被管理政策封鎖，未完成實際 UI 測試；遠端 GitHub Actions 也尚未執行。部署後須確認 Actions 成功、九頁可開啟、資料備份及還原正常。
