# SmartHome Projects V2

全新智慧家庭專案。已建立架構文件與模組化 FastAPI 後端工程底座；Warehouse 與 Smart Home 業務功能尚未實作。不沿用舊專案程式碼。

## 技術基線（使用者已指定）
- **Frontend**：React + TypeScript + Vite，採響應式介面與 API client 分層。
- **Backend**：Python 3.12、FastAPI、Pydantic；REST API 以 `/api/v1` 版本化。
- **Database**：正式環境 PostgreSQL；本機可用 SQLite 開發。SQLAlchemy 2 與 Alembic 管理 schema/migrations。
- **Device**：ESP8266 Arduino Core / C++，透過 MQTT 與後端整合。
- **Integration**：MQTT broker（Mosquitto 作本機開發候選），TLS/帳密與 topic ACL 為正式環境基線。
- **Quality**：Frontend 使用 Vitest/Testing Library；Backend 使用 pytest；整合測試獨立標記。
- **Dev tooling**：Git；Docker Compose 可作為後續本機依賴服務的選項，並非目前必備。

技術基線已按使用者指定。登入提供者、部署目標、認證細節與實際硬體型號仍待確認；後端工程底座已實作，產品業務功能尚未開始。

## 目錄

| 路徑 | 用途 |
|---|---|
| `frontend/` | Web UI 應用程式（目前僅規格文件） |
| `backend/` | FastAPI 共用 API 與模組化領域服務底座 |
| `database/` | schema、migration 與資料庫說明 |
| `esp8266/` | ESP8266 韌體專案 |
| `integration/` | MQTT 與外部服務整合規格 |
| `docs/` | 架構、技術規格、環境與決策文件 |
| `scripts/` | 可重複使用的開發／維護指令 |
| `tests/` | 跨元件與端對端測試規劃 |

## 開始之前
1. 安裝 Git、Node.js LTS、Python 3.12+、PostgreSQL、MQTT broker；韌體開發另需 Arduino CLI 或 PlatformIO 與相容 ESP8266 開發板。
2. 後端本機設定使用 `backend/.env.example` 範本；勿提交 `.env`。
3. 依 [後端 README](backend/README.md) 安裝依賴並啟動 API；其他元件工具鏈依 [環境與開發流程](docs/DEVELOPMENT.md) 建立。

後端已有可執行 API 與初始 migration scaffold；尚無產品業務功能、完整業務資料表或可部署設定。

## 安全與 Git
- Git 身分須由使用者提供，並且只寫入本專案 local config。未取得可驗證 Email 前不設定身分、不建立 commit。
- 不在 repository 或韌體原始碼保存憑證。正式部署、遠端推送及發布均需另行明確指示。

## 文件
- [技術規格](docs/TECHNICAL_SPEC.md)
- [架構概覽](docs/ARCHITECTURE.md)
- [環境與開發流程](docs/DEVELOPMENT.md)
- [變更紀錄](CHANGELOG.md)

## 架構設計
- [完整系統架構](docs/SYSTEM_ARCHITECTURE.md)：系統圖、前後端、資料流、資料庫、離線同步、ESP8266、權限、安全與時程。
- [API 通訊規格](docs/API_CONTRACT.md)：共用 API 慣例、模組端點、錯誤與同步契約。
- [後端啟動與測試](backend/README.md)
