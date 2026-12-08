# ESP8266 智慧家庭中樞韌體

這是 SmartHome_Projects 的 ESP8266 韌體基礎專案，使用 PlatformIO 與 Arduino Framework。

## 目前狀態

- 目標板型：NodeMCU ESP8266 V3，PlatformIO 使用 `nodemcuv2`（NodeMCU ESP-12E 相容設定）。
- `src/main.cpp` 目前只輸出啟動資訊與硬體待確認提示。
- 尚未加入螢幕、溫濕度感測器、Wi-Fi、天氣 API 或 My Warehouse API。
- 沒有寫入 Wi-Fi 密碼，也沒有假設 GPIO 接線。

## 建置與序列監控

```bash
pio run
pio device monitor -b 115200
```

序列埠速率為 115200。實際編譯需要已安裝 PlatformIO Core 或 VS Code PlatformIO 擴充套件。

## 待確認硬體

1. 螢幕型號、介面、解析度、供電電壓與接線。
2. 溫濕度感測器型號、供電電壓與接線。
3. 完成硬體採購與接線後，再決定必要函式庫與 GPIO。
