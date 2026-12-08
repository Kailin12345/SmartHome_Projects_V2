# FastAPI Backend

模組化 FastAPI 後端，提供 Warehouse / Smart Home API 與使用者認證、角色授權。

## 環境

```powershell
cd backend
Copy-Item .env.example .env
.\.venv\Scripts\Activate.ps1
pip install -r requirements-lock.txt
```

`DATABASE_URL` 預設 SQLite，方便本機啟動；正式環境必須設定 PostgreSQL URL，例如 `postgresql+psycopg://user:password@host:5432/database`。請只在本機 `backend/.env` 或部署 Secret Store 設定憑證，不要提交 `.env`。

## 啟動與測試

```powershell
uvicorn app.main:app --reload
pytest
```

- Health: `GET http://127.0.0.1:8000/api/v1/health`
- OpenAPI UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- Alembic: `alembic upgrade head`（建立業務資料表時新增 migration；不在應用啟動時自動建表）

## 認證與權限

設定 `JWT_SECRET_KEY` 為至少 32 bytes 的隨機祕密（例如使用密碼管理器產生），不可提交實際祕密至 Git。未設定時，認證端點會回應 503。新註冊帳號預設為平台 Staff，且不會自動取得任何倉庫存取權。

建立第一位平台管理員（部署環境先設定 `BOOTSTRAP_ADMIN_EMAIL`、`BOOTSTRAP_ADMIN_PASSWORD`，密碼至少 12 字元），在 `backend/` 執行：

```powershell
python -m app.scripts.create_admin
```

管理員可在 `/api/v1/auth/users` 管理帳號及平台角色、建立倉庫及授予倉庫角色。Manager 只能在其已授權倉庫內管理倉庫資料與商品，並將成員授權為 Staff；倉庫 Staff 可查詢商品及執行入庫／出庫。倉庫端點會依登入身分與會員關係驗證資料範圍。

主要端點：

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`
- `POST /api/v1/auth/refresh`（refresh token 會輪替）, `POST /api/v1/auth/logout`
- `GET /api/v1/auth/me`
- `GET/POST /api/v1/auth/warehouses`, `PATCH /api/v1/auth/warehouses/{warehouse_id}`
- `GET /api/v1/auth/warehouses/{warehouse_id}/products`
- `POST/PATCH /api/v1/auth/warehouses/{warehouse_id}/products[/{product_id}]`（Manager/Admin）
- `POST /api/v1/auth/warehouses/{warehouse_id}/inventory/transactions`（receipt/issue）
- `PUT /api/v1/auth/warehouses/{warehouse_id}/members/{user_id}?role_name=Staff`
- `POST /api/v1/auth/forgot-password`

忘記密碼端點目前只回報 `email_not_configured` / `email_sent: false`，不會建立可用重設連結或假稱已寄送。設定郵件服務後，才應啟用重設 token 發送流程。

Python 執行環境：3.12；`requirements.txt` 記錄支援版本範圍，`requirements-lock.txt` 固定目前驗證過的依賴版本。更新依賴後需重新產生並驗證 lockfile。
