# 變更紀錄

本檔記錄 SmartHome Projects V2 的重要變更。格式參考 Keep a Changelog；未發布內容放在 `Unreleased`。

## [Unreleased]
### Added
- 建立全新 V2 專案骨架與繁體中文文件。
- 新增技術選型提案、架構概覽、開發規範與環境檢查文件。
- 新增環境變數範本與秘密／產物忽略規則。
- 新增模組化 FastAPI 後端底座：版本化 API、Health Check、CORS、Problem Details 錯誤、設定、Logging、SQLAlchemy/Alembic 與 pytest。
- 新增 SQLite 本機開發設定及正式環境 PostgreSQL URL 驗證。

### Notes
- 尚未實作 Warehouse 或 Smart Home 產品業務功能。
- 技術選型與實際硬體、需求、部署環境仍待確認。
