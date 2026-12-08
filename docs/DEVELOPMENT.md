# 環境與開發流程

## 工具需求
- Git（已檢查：2.55.0.windows.3）
- Node.js LTS 與 npm（已檢查：Node 26.13.1、npm 11.20.0；Node 26 為 Current，建議切換至受支援 LTS）
- Python 3.12+（已檢查：3.12.7）
- PostgreSQL CLI/服務（`psql` 未找到）
- Docker（未找到；可選的本機服務替代方案）
- Arduino CLI 或 PlatformIO（`arduino-cli` 未找到；韌體開發時需要）

版本檢查只確認目前可執行檔；尚未檢查服務是否安裝、是否啟動、硬體可連線或套件相容性。

## 起始流程與目前狀態
FastAPI 後端工程底座已建立於 `backend/`，使用 Python 3.12、requirements manifest/lockfile、SQLite 本機資料庫與 Alembic；執行和測試命令見 [backend README](../backend/README.md)。Frontend 與 firmware 尚未加入套件設定或依賴。

1. 安裝並確認前述工具，選定 Node.js LTS、Python 版本與資料庫版本。
2. 後端複製 `backend/.env.example` 為 `backend/.env`；秘密不得提交。
3. 後端以 `requirements-lock.txt` 重現安裝；其他元件開始實作前再建立各自套件設定與 lockfile。
4. 後端目前有 pytest 基礎測試；開始各元件實作時補足 lint/type-check/CI，並讓本機與 CI 使用相同命令。
5. 新增功能時同步更新規格、使用文件、測試及 `CHANGELOG.md`。

## Git 身分
Git 已初始化，但此 repository 的 local `user.name` 與 `user.email` 尚未設定。請提供姓名／顯示名稱及 GitHub noreply Email，之後只寫入本專案 `.git/config`。未提供前不建立 commit；不設定 global 身分、不新增 remote、不推送。
