# 技術規格（使用者指定基線）

## 目的與狀態
此文件記錄使用者指定的工程技術基線。實際需求、功能清單、設備型號與部署限制尚待確認；這些未決細節不改變已指定的核心技術。

## 已指定技術
| 層 | 技術 | 狀態／限制 |
|---|---|---|
| 前端 | React、TypeScript、Vite、PWA、IndexedDB | 固定；目前尚未建立前端程式 |
| API | Python、FastAPI、Pydantic | 固定；後端工程底座已建立，Python 3.12 |
| Persistence | PostgreSQL、SQLAlchemy、Alembic | 固定；正式環境 PostgreSQL，本機可 SQLite |
| Device | PlatformIO、Arduino Framework、ESP8266 | 固定；需依實際板型、記憶體與感測器驗證相容性 |
| Messaging | MQTT（Smart Home 裝置通訊） | 架構必需；broker/版本/QoS 需依環境確認 |
| Tests | pytest（後端）、前端與整合測試工具 | pytest 已設；前端工具於該模組實作時建立 |

## 待需求確認
- 需要管理哪些房間、裝置、感測器與致動器？ESP8266 的板型／周邊為何？
- 使用者／家庭數量、登入與權限模型，以及遠端存取需求？
- 是否需要即時 UI、歷史資料、告警、排程、自動化規則？資料保留多久？
- 部署目標（本機主機、NAS、雲端）、可用性、網路拓樸與備份需求？
- 是否允許 ESP8266 firmware OTA？裝置配對、輪替憑證與撤銷流程？
- 隱私、安全、法規、語言及無障礙要求？

## 品質門檻（功能開發開始後）
- 每個 API／訊息契約有 schema 與正反向測試；每個需求列出驗收條件。
- Migration 可在空資料庫套用；重要變更說明相容性與回復策略。
- 關鍵控制流程涵蓋 timeout、斷線、重試與重複訊息情境。
- 日誌不得包含密碼、token、敏感 payload；預設採最小權限。
- 建置與檢查須在 README 記錄，且不依賴開發者私有機器狀態。
