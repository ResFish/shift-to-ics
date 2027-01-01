# 排班器

使用 **Gemini API** 辨識排班表圖片（支援電腦印刷與手寫混合日期），在深色月曆介面中預覽、補填時間與手動微調，最後匯出標準 **`.ics` 行事曆檔案**，可直接傳到 iPhone 或電腦匯入行事曆。

---

## 快速開始（免安裝，推薦）

1. 到 **[Releases](https://github.com/Lindyy06/shift-to-ics/releases)** 頁面下載最新的 **`排班器.exe`**。
2. 執行 **`排班器.exe`**（若 Windows 跳出藍框警告，點「**其他資訊 → 仍要執行**」）。
3. **首次啟動**會自動跳出「API 設定」視窗：
   - 到 [Google AI Studio](https://aistudio.google.com/apikey) 取得免費的 Gemini API Key。
   - 貼上 Key 並按「**儲存並開始**」。
   - 之後打開程式不用重填。

---

## 使用方式

1. **拖曳圖片**到上方虛線區塊，或點擊區塊選擇檔案（支援 `.png`、`.jpg`、`.jpeg`、`.webp`）。
2. 在彈出的視窗確認 **人名**、**行程名稱**（預設為「班」）、**參考年月**，按 Enter 或點擊「**開始辨識**」。
3. 辨識完成後：
   - **藍色**：已辨識出時間的上班日
   - **橘色**：有辨識到代號但缺少時間（點底部「**班別設定**」可一次補齊所有同代號日期）
   - **灰色**：休假或未辨識
4. 確認無誤後點擊「**匯出 .ics 檔**」。

---

## 匯入到 iPhone 行事曆

1. 將匯出的 `.ics` 檔透過 AirDrop、LINE 或「檔案」App 傳到 iPhone。
2. 直接點擊該 `.ics` 檔案，iOS 會跳出系統預覽畫面。
3. 選擇要放入的行事曆分類，點擊「**全部加入**」完成匯入。
   - 備註：若無法成功匯入則直接將 `.ics` 檔拖進行事曆即可。

---

## 簡介

這是一個將排班表圖片轉為 `.ics` 行事曆的桌面工具，主要針對台灣常見的紙本／拍照班表（電腦印刷姓名、手寫日期、班別代號混用）設計。

- **降低手寫誤判與漏班**：辨識時會以星期交叉核對日期，並自動補齊缺漏的日期區間（標示為未辨識），避免直接漏掉某一天。
- **班別代號批次套用**：遇到只有代號沒有時間的格子（如 `早8`、`晚8`），在「班別設定」填寫一次即可套用到整張月曆的同代號日期。
- **無帳號門檻、本機執行**：不需綁定 Google 或 iCloud 帳號，也不經過第三方伺服器；只需自備免費的 Gemini API Key，設定檔僅儲存在本機。
- **免安裝環境**：提供打包好的 `.exe`，首次開啟貼上 API Key 即可使用，不需安裝 Python 或手動編輯 `.env`。

---

## 開發者／自行執行原始碼

```powershell
git clone [https://github.com/Lindyy06/shift-to-ics.git](https://github.com/Lindyy06/shift-to-ics.git)
cd shift-to-ics
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

打包成單一執行檔：

```powershell
pip install pyinstaller
pyinstaller -F -w -n 排班器 main.py
```

---

## 注意事項

- 程式產生的 `config.json`（個人 API Key）、`shifts.json`（個人班別）與匯出的 `*.ics` 皆已列入 `.gitignore`，請勿手動公開分享。
- 預設使用 `gemini-3.5-flash-lite` 模型，一般個人每月辨識用量通常在免費額度內。