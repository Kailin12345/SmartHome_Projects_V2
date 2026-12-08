# PostgreSQL 資料庫結構

此文件對應 `backend/app/models/` 與 Alembic revisions。正式資料庫使用 PostgreSQL；SQLite 僅供本機開發與測試。資料庫以 `auth`、`warehouse`、`smart_home`、`audit` schema 隔離；SQLite 測試透過 SQLAlchemy `schema_translate_map` 將這些 schema 映射至同一測試 DB。

## ERD

```mermaid
erDiagram
  USERS ||--o{ USER_ROLES : assigned
  ROLES ||--o{ USER_ROLES : grants
  ROLES ||--o{ ROLE_PERMISSIONS : includes
  USERS ||--o{ WAREHOUSE_MEMBERS : member
  ROLES ||--o{ WAREHOUSE_MEMBERS : scoped_role
  WAREHOUSES ||--o{ WAREHOUSE_MEMBERS : has
  USERS ||--o{ WAREHOUSES : owns
  WAREHOUSES ||--o{ LOCATIONS : contains
  LOCATIONS ||--o{ LOCATIONS : parent_of
  WAREHOUSES ||--o{ CATEGORIES : classifies
  CATEGORIES ||--o{ CATEGORIES : parent_of
  WAREHOUSES ||--o{ PRODUCTS : owns
  CATEGORIES ||--o{ PRODUCTS : categorizes
  PRODUCTS ||--o{ PRODUCT_IMAGES : illustrated_by
  PRODUCTS ||--o{ PRODUCT_NFC_TAGS : tagged_by
  WAREHOUSES ||--o{ SUPPLIERS : works_with
  PRODUCTS ||--o{ PRODUCT_SUPPLIERS : supplied_by
  SUPPLIERS ||--o{ PRODUCT_SUPPLIERS : supplies
  WAREHOUSES ||--o{ INVENTORY : scopes
  PRODUCTS ||--o{ INVENTORY : counted_in
  LOCATIONS ||--o{ INVENTORY : stores
  INVENTORY ||--o{ INVENTORY_TRANSACTIONS : history
  USERS ||--o{ INVENTORY_TRANSACTIONS : performed
  USERS ||--o{ SYNC_LOGS : syncs
  USERS ||--o{ HOME_SITES : owns
  HOME_SITES ||--o{ HOME_MEMBERS : has
  USERS ||--o{ HOME_MEMBERS : member
  ROLES ||--o{ HOME_MEMBERS : scoped_role
  HOME_SITES ||--o{ DEVICES : contains
  DEVICES ||--o{ DEVICE_SETTINGS : configured_by
  DEVICES ||--o{ SENSOR_READINGS : reports
  HOME_SITES ||--o{ AUTOMATION_RULES : automates
  USERS ||--o{ AUTOMATION_RULES : authors
  DEVICES ||--o{ DEVICE_EVENTS : emits
```

`users`、`roles`、`role_permissions`、`user_roles` 在 `auth`；倉庫表與 `sync_logs` 在 `warehouse`；home/device/settings/readings/rules 在 `smart_home`；append-only `device_events` 在 `audit`。商品、分類與庫存只由 Warehouse domain 擁有，不建立 Smart Home 複本。

## 共通資料規則
- 所有主鍵為 UUID，由應用程式以 `uuid4` 產生；跨模組 FK 明確指向 `auth.users` 或其他 schema 的資源。
- 核心資料表使用 `created_at`、`updated_at`（UTC timezone-aware timestamp，DB server default；SQLAlchemy 更新時更新 `updated_at`）。不可變歷史資料只設 `created_at`。
- 刪除策略：關聯資料依 FK 採 `CASCADE`；歷史交易／事件及正在被引用的商品或裝置採 `RESTRICT`；使用者被刪除時歷史 actor 設為 `NULL`。正式操作以狀態封存而非硬刪除為主。
- email、外部 auth subject、warehouse code、hardware ID、NFC fingerprint 等唯一識別欄位有 unique constraint；email 在寫入前須正規化大小寫。
- DB status 欄位由 CHECK constraint 限定合法值；建立資料的 Pydantic/service 層需使用相同允許值。
- JSON configuration/automation/event payload 使用 PostgreSQL JSONB；SQLite 測試使用 JSON 相容型別。

## 模組資料表

| Schema.table | 主要欄位與規則 | Unique / Index |
|---|---|---|
| `auth.users` | `auth_subject`, `email`, `display_name`, `status`, `last_login_at`；不保存 OIDC 密碼 | subject/email unique；status check |
| `auth.roles` | module（platform/warehouse/smart_home）、name、description、system flag、status | `(module,name)` unique |
| `auth.role_permissions` | role_id + permission_key | 複合主鍵 |
| `auth.user_roles` | 僅平台層 global role assignment | `(user_id,role_id)` 複合主鍵 |
| `warehouse.warehouses` | code/name/owner/status | code unique；status check |
| `warehouse.warehouse_members` | warehouse/user/role/status | `(warehouse_id,user_id)` unique；user/status index |
| `warehouse.locations` | warehouse/code/parent/name/status | `(warehouse_id,code)` unique；同倉庫 parent FK；warehouse/status index |
| `warehouse.categories` | warehouse/name/parent/description/status | `(warehouse_id,name)` unique；同倉庫 parent FK；warehouse/parent index |
| `warehouse.products` | warehouse/SKU/category/name/unit/cost/status | `(warehouse_id,sku)` unique；category 同倉庫 FK；warehouse/category/status index |
| `warehouse.product_images` | product/image URL/alt/sort/status | `(product_id,sort_order)` unique；排序非負；product/status index |
| `warehouse.product_nfc_tags` | product/UID HMAC fingerprint/key version/status | fingerprint unique；不把原始 UID 當秘密或認證因子 |
| `warehouse.suppliers` | warehouse/supplier code/name/contact/status | `(warehouse_id,supplier_code)` unique；warehouse/status index |
| `warehouse.product_suppliers` | warehouse/product/supplier/supplier SKU/preferred | product/supplier unique；複合 FK 保證兩者屬同倉庫 |
| `warehouse.inventory` | warehouse/product/location/quantity/version/status | product/location unique；非負 quantity；複合 FK 保證商品與儲位同倉；location/status index |
| `warehouse.inventory_transactions` | inventory/user/idempotency key/type/delta/quantity after/reason/reference | idempotency key unique；delta 非零、after 非負；inventory/time 與 user/time index |
| `warehouse.sync_logs` | user/operation ID/module/type/status/payload hash/error/time | `(user_id,operation_id)` unique；module/status/time index；不保存原始敏感 payload |
| `smart_home.home_sites` | owner/name/timezone/status | status check |
| `smart_home.home_members` | site/user/role/status | `(site_id,user_id)` unique；user/status index |
| `smart_home.devices` | site/hardware ID/name/type/firmware/status/last seen | hardware ID unique；site/status index |
| `smart_home.device_settings` | device/key/JSON value/version/status | `(device_id,setting_key)` unique |
| `smart_home.sensor_readings` | device/sensor/source ID/decimal value/unit/quality/recorded/received time | source dedupe unique；device/time、sensor/time indexes |
| `smart_home.automation_rules` | site/creator/name/trigger/actions/enabled/version/status | `(site_id,name)` unique；site/status/enabled index |
| `audit.device_events` | device/source event/type/JSON payload/occurred/created time | `(device_id,source_event_id)` unique；device/time、type/time indexes |

Warehouse status values: `active`, `inactive`, `archived`（membership 另含 `invited`, `suspended`）；NFC tag: `active`, `disabled`, `lost`；device: `provisioning`, `online`, `offline`, `disabled`, `error`；sensor quality: `valid`, `suspect`, `invalid`；sync status: `received`, `applied`, `duplicate`, `conflict`, `rejected`。使用者不含密碼欄位，認證由外部 IdP subject 對應。

## 庫存原子性與異動歷史
- `Inventory.quantity` 是查詢用目前餘額；所有修改必須透過 `app.services.inventory.apply_inventory_change`，禁止直接由 API route 更新。
- 服務在同一 SQLAlchemy transaction 內確保唯一的 product/location 庫存列、鎖定該列（PostgreSQL `SELECT ... FOR UPDATE`；新列以 `INSERT ... ON CONFLICT DO NOTHING` 建立）、檢查非負數、更新 quantity/version，並新增不可變 `inventory_transactions`（delta 與 after snapshot）。任一步驟失敗會 rollback，餘額和歷史不會只更新其中一邊。
- `idempotency_key` 可避免重送造成重複入帳；同 key 同操作回傳原交易，同 key 不同內容拒絕。數量使用 `NUMERIC(14,3)`，金額使用 `NUMERIC(14,4)`，避免浮點誤差。
- PostgreSQL row lock 只序列化同一庫存列的寫入，不阻塞其他商品／儲位。SQLite 只供開發和測試，不能作多使用者正式庫存併發庫。
- 庫存採非負約束；如業務需允許負庫存，須先變更 CHECK constraint 與測試、規格，不能只略過 service 驗證。

## Migration
- `0001_module_schemas` 建立 PostgreSQL 模組 schema；`0002` 建立以上實體表、外鍵、unique/check constraints 與索引。
- 本機驗證：`cd backend; alembic upgrade head`；查 revision：`alembic current`。SQLite 透過 schema translation 執行相同 migration；PostgreSQL schema 是正式部署目標。
- Migration 檔是固定版本，不應回頭修改已部署 revision；模型調整用新 revision 並審查 autogenerate 的 FK、索引與 downgrade 順序。
