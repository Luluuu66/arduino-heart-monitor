# Arduino 脈搏監測與回放

用來觀察紅外光感測器的原始 ADC、濾波波形和頻譜，並比較波峰法與 FFT 的心率估測。也可以不接硬體，使用模擬訊號練習錄製和回放。

## 電腦教室快速啟動

1. 在 Windows 10／11 x64 下載 [main 分支 ZIP](https://github.com/Luluuu66/arduino-heart-monitor/archive/refs/heads/main.zip)，將**整個資料夾解壓縮**到桌面或其他可寫入的位置。
2. 接好 Arduino 後，雙擊 `Run-HeartMonitor.cmd`。只想展示模擬心率時，雙擊 `Run-Demo.cmd`。
3. 首次執行請保持連網並等待視窗開啟。這兩個啟動檔會在專案內下載並核對 uv，準備 Python 3.12 及安裝套件。
4. **如果 uv 安裝失敗，且電腦已有 Anaconda 或 Miniconda，請雙擊 `Run-HeartMonitor-Conda.cmd` 進行實機量測。**

啟動檔會重用同一資料夾內的環境。換電腦或搬移資料夾時請重新解壓原始 ZIP。請勿直接在 ZIP 中執行。

## Conda 備用啟動方式

雙擊 `Run-HeartMonitor-Conda.cmd`，首次會用 Conda 在 `.runtime\conda` 建立 Python 3.12 環境，再用 pip 安裝 `requirements.txt` 中的套件。往後雙擊同一檔案即可重用環境。整個流程不使用 uv。首次安裝仍需連上 conda-forge 和 PyPI，可能需要幾分鐘，請保持視窗開啟。

如果顯示找不到 Conda，請先確認已安裝 Anaconda 或 Miniconda。若安裝在自訂位置，請開啟 Anaconda Prompt，將 CMD 檔拖進視窗後按 Enter。要用 Conda 模擬展示，可從專案目錄執行 `Run-HeartMonitor-Conda.cmd --demo`。

### 手動建立具名環境（可選）

已有 Anaconda 或 Miniconda 時，可在解壓後的專案資料夾開啟 Anaconda Prompt，執行下列指令。首次建立環境需連網。Conda 透過 conda-forge 安裝 Python 3.12 與 pip，再由 pip 讀取同一份 `requirements.txt`。

```bat
conda env create -f environment.yml
conda activate arduino-heart-monitor
python heart_monitor.py
```

手動建立的具名環境與 CMD 的專案環境分開使用。手動啟用後，模擬展示可執行 `python heart_monitor.py --demo`。要更新具名環境可執行 `conda env update -n arduino-heart-monitor -f environment.yml`。

## 操作

- 雙擊 `Run-Demo.cmd` 直接展示 72 BPM，不會嘗試開啟序列埠。72 BPM 對應 1.2 Hz，方便對照時間與頻率。模擬訊號含次峰、低頻漂移及固定種子的雜訊。
- 使用 Arduino 時，先上傳 `analogread/analogread.ino`，關閉其他序列監控視窗，雙擊 `Run-HeartMonitor.cmd`。必要時修改 COM 埠再按「連線／重連」。
- 可在視窗內按「Demo」切換來源。命令列可執行 `python heart_monitor.py --demo` 或 `python heart_monitor.py --port COM3`，需已安裝相依套件。
- 「波形秒數」可選 5、10、15、20、25、30 秒。預設 10 秒便於看完整分析窗。切換只改變波形範圍，紅點標示最近分析窗內的候選波峰。

## 錄製、回放及匯出

1. 啟動 Demo 或連線後按「開始錄製」，選擇新的 CSV 檔名。可暫停及繼續錄製，畫面持續更新。建議首次錄製至少 12 秒，涵蓋穩定期和完整分析窗。
2. 按「停止並儲存」。切換來源、斷線或關閉視窗也會結束錄製。CSV 採新檔建立，不覆蓋既有檔案。
3. 按「開啟 CSV 回放」選擇錄好的檔案。程式依時間戳以原速回放，可暫停或繼續。播完保留最後畫面，重播可重新開檔。檔案會整份載入記憶體。
4. 「匯出波形 PNG」儲存目前三張圖。

| CSV 欄位 | 內容 |
| --- | --- |
| time_s | 從首筆錄製起算的秒數，包含暫停的時間 |
| adc | 0～1023 原始讀值 |
| filtered | 當下帶通濾波結果 |
| peak_bpm、fft_bpm | 收到該筆資料時最近一次更新的估計，尚無估計則留白 |
| segment | 分段編號。間隔超過 30 ms（標稱 100 Hz 的三個週期）時換段 |

回放以 100 Hz 的本程式錄製檔為準，時間須嚴格遞增。程式跳過分段間的空檔並重設濾波器，以免跨段計算心跳。回放使用原始 ADC 重算，若從量測途中開始錄製，起始結果可能和存檔時不同。

## 如何判讀

兩法共用 0.5～5 Hz 帶通濾波及最多 8 秒分析窗，避開剛接觸的 1.5 秒。波峰法保留間隔篩選與中位數平滑。FFT 至少等待 4 秒有效資料，讓低頻訊號也能累積兩個以上週期。頻譜使用 Hann 窗和 8192 點補零，在 35～190 BPM 尋找主峰。補零只加密頻率格點。

介面分別顯示兩個估計。差距在 60 除以有效秒數的範圍內會提示接近，這個經驗門檻取自觀測窗的基本頻率間距。若其中一值接近另一值的兩倍，會提示可能倍頻。兩法使用相同訊號，可能同時受干擾。提示未經實體校準，程式不會自動合併或修正 BPM。

## 模組與測試

- `heart_monitor.py` 負責序列埠、資料來源切換和即時畫面更新。
- `monitor_view.py` 負責 Qt 6 版面、字元波帶、控制按鈕和三張圖表的樣式。
- `pulse_analysis.py` 負責接觸判斷、濾波、波峰、FFT 及一致性提示。
- `pulse_io.py` 負責模擬訊號、錄製及 CSV 回放。
- 首次啟動完成後，在專案資料夾執行 `.\.venv\Scripts\python.exe -m unittest -v test_monitor`。介面測試使用 Qt 離屏模式與模擬序列埠，不需要實體 Arduino。
