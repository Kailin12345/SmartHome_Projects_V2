# SmartHome_Projects_V2 系統架構設計

> 狀態：架構基線 v1；採用使用者指定技術。此設計不包含業務功能實作。硬體型號、NFC reader 型式、部署環境與身份提供者尚未確認，相關介面以可替換 adapter 設計。

## 1. 系統架構圖

```mermaid
flowchart LR
  subgraph Clients[使用者端]
    W[Warehouse PWA<br/>React + TypeScript + Vite]
    H[Smart Home PWA<br/>React + TypeScript + Vite]
    IDB[(IndexedDB<br/>各模組獨立資料庫/namespace)]
    NFC[NFC Reader<br/>Web NFC / USB-HID / Local bridge adapter]
  end
  subgraph API[統一後端 API：單一 FastAPI 部署]
    GW[/API v1 Router/]
    IAM[Identity & Access<br/>共用認證/授權]
    WH[Warehouse domain<br/>商品/庫存/NFC]
    SH[Smart Home domain<br/>站點/裝置/控制]
    SYNC[Offline Sync service]
    EVT[Audit + Event/Outbox]
  end
  DB[(PostgreSQL<br/>auth / warehouse / smart_home / audit schemas)]
  MQTT[(MQTT Broker<br/>TLS + ACL)]
  ESP[ESP8266<br/>PlatformIO + Arduino]
  W -->|HTTPS REST| GW
  H -->|HTTPS REST| GW
  W <-->|離線快取/待送操作| IDB
  H <-->|離線快取/待送操作| IDB
  NFC --> W
  GW --> IAM
  GW --> WH
  GW --> SH
  GW --> SYNC
  IAM --> DB
  WH --> DB
  SH --> DB
  SYNC --> DB
  EVT --> DB
  SH <-->|發布命令/接收狀態| MQTT
  ESP <-->|MQTT/TLS| MQTT
```

**部署單位**：一個前端 workspace 可輸出兩個獨立 PWA entry/app（Warehouse、Smart Home），共用 design system、API client 與登入狀態；後端是一個 API service，但以路由、依賴注入、service/repository 與資料庫 schema 劃分業務模組。MQTT broker 是傳輸基礎設施，不是另一套商品或庫存後端。

## 2. 前後端架構

### Frontend（React / TypeScript / Vite / PWA）
- `apps/warehouse`、`apps/smart-home`：獨立 app shell、路由、manifest、權限導覽；不互相 import 業務頁面。
- `packages/ui`、`packages/api-client`、`packages/auth`、`packages/offline-core`：只放跨模組通用能力與傳輸型別。不得將 Warehouse 商品／庫存模型放進共用 package 供 Smart Home 使用。
- 每個 app 有自己的 feature、domain type、IndexedDB object stores、query/cache 與 service worker cache policy。
- IndexedDB 只保存授權範圍內、同步所需的最小資料；敏感資料不進 Cache Storage。登出、撤權或切換帳號時清除該帳號本機資料。
- NFC 使用 `NfcReaderAdapter` 介面：支援能力檢測後才選 Web NFC；USB-HID 鍵盤型 reader 透過專用輸入元件；需廠商 driver 的 reader 由本機 bridge adapter 提供。原始 NFC UID 預設不作使用者識別憑證。

### Backend（Python / FastAPI / SQLAlchemy / Alembic）
- 單一 ASGI API，`/api/v1/auth`、`/api/v1/warehouse`、`/api/v1/smart-home`、`/api/v1/sync`、`/api/v1/devices` 路由分組。
- 分層：`api`（HTTP schema/依賴）→ `application`（use cases）→ `domain`（規則/值物件）→ `infrastructure`（SQLAlchemy、MQTT、NFC/event adapters）。路由不得直接操作 ORM session 執行業務規則。
- Warehouse 與 Smart Home 使用各自 Python package、service、repository、ORM metadata/table namespace 和 migration ownership；共用 IAM、audit、transaction helpers、error envelope、時間/ID 型別。
- 同一 PostgreSQL cluster 可用獨立 schema 隔離模組；Alembic migration 有清楚的 module revision 命名與依賴順序。跨模組僅以穩定 ID/公開 application interface 互通，禁止直接查詢對方 ORM 或複製資料表。
- MQTT 由 Smart Home application service 經 gateway adapter 存取；HTTP request 不等待裝置實際動作完成，命令回覆為已接受與 command ID，結果以狀態 API/event 查詢。

## 3. 資料流向圖

```mermaid
sequenceDiagram
  actor User as 使用者
  participant PWA as React PWA
  participant IDB as IndexedDB Outbox
  participant API as FastAPI /sync + domain API
  participant PG as PostgreSQL
  participant Broker as MQTT Broker
  participant Device as ESP8266
  User->>PWA: 掃描 NFC / 發送設備控制
  alt Warehouse 操作（線上）
    PWA->>API: HTTPS + access token + Idempotency-Key
    API->>PG: 權限檢查、交易寫入、稽核
    PG-->>API: commit + server version
    API-->>PWA: 200/201 + resource/version
  else Warehouse 操作（離線）
    PWA->>IDB: 存 operationId、baseVersion、payload
    PWA-->>User: 顯示待同步狀態，不宣稱已寫入伺服器
    PWA->>API: 網路恢復後 push batch
    API->>PG: 去重、授權重驗、衝突判定、交易套用
    API-->>PWA: 每筆 applied / duplicate / conflict / rejected
    PWA->>API: pull since cursor
    API-->>PWA: 變更與新 cursor
    PWA->>IDB: 更新快取、移除已確認 outbox
  else Smart Home 控制（線上）
    PWA->>API: POST command
    API->>PG: 建立 command（accepted）
    API->>Broker: 發布 commandId/topic/payload
    Broker->>Device: MQTT/TLS command
    Device-->>Broker: ack/state
    Broker-->>API: 回報（consumer）
    API->>PG: 更新 command 狀態與遙測
    PWA->>API: GET command/status
    API-->>PWA: queued / sent / succeeded / failed / expired
  end
```

線上寫入與離線同步均使用相同 domain application service、授權規則、驗證及 audit；禁止為離線另造一套業務規則。

## 4. API 通訊規格

完整 endpoint、request/response、狀態碼與版本規則見 [API_CONTRACT.md](./API_CONTRACT.md)。基線：HTTPS JSON REST、`/api/v1`、UUID、UTC ISO-8601、`application/json`；錯誤用 RFC 9457 Problem Details；分頁用 cursor；破壞性變更升 major API version。

## 5. 資料庫關聯圖

完整 ERD、表欄位、唯一限制、索引、狀態值與庫存交易規則見 [DATABASE_SCHEMA.md](./DATABASE_SCHEMA.md)。SQLAlchemy models 和 migration 是可執行 schema 的 source of truth，不以此摘要圖取代實際結構。

模組 schema：`auth`（共用使用者/角色）、`warehouse`（My Warehouse）、`smart_home`（裝置/自動化）、`audit`（設備事件）。商品與庫存只有 Warehouse domain 擁有；Smart Home 不複製商品或庫存表。
## 6. 離線同步架構
- 每個 PWA app 有版本化 IndexedDB schema、快取表與 append-only outbox；outbox 欄位：`operationId` UUID、`module`、`aggregateType/id`、`operationType`、payload schema version、`baseVersion`、client timestamp、依賴 operation IDs、sync status。不得只保存「最後表單狀態」而失去操作意圖。
- 只允許明確核准的離線操作。倉庫盤點／收貨等數量變更採 append-only movement；不得在 client 直接覆蓋 stock balance。掃描可離線排隊，但必須標示待同步，不表示交易已完成。
- 推送 batch：最多 100 ops/請求（可由負載測試調整），以 operationId 唯一去重；同一 ID/相同 payload 回傳原結果，同 ID/不同 payload 回 409。逐筆回傳，不因單筆衝突使整批失敗。
- Pull 使用不透明 cursor，保證穩定排序與重取安全；收到 server change 後更新本機版本。帳號授權在服務端每次同步時重新驗證；撤權後拒絕資料變更並要求清除受限快取。
- 衝突：不可合併欄位回 409 + server version/current summary；庫存以 ledger movements 串行化，使用資料庫 transaction/locking 並由 domain rule 驗證負庫存政策；偏好/非關鍵設定可採明確的 last-write-wins（server timestamp），不得套用到安全或控制狀態。
- 網路重試 exponential backoff + jitter；429 尊重 `Retry-After`；401 先刷新 token，刷新失敗停止同步；不可重試的 validation/permission error 標記為需使用者處理。裝置控制不支援瀏覽器離線排隊後無提示執行；離線只可暫存草稿，不承諾稍後自動觸發實體動作。
- 同步狀態可見：待同步數、最後同步時間、每筆成功／衝突／拒絕。不可用本機時鐘決定伺服器順序。

## 7. ESP8266 通訊架構
- ESP8266 以 PlatformIO + Arduino Framework 建置；裝置透過 Wi-Fi 連 broker，不直接暴露在公網、不連 PostgreSQL、不持有後端 API 管理權限。
- Smart Home service 建立持久化 command，再透過 MQTT gateway 發布；broker ACL 限定每個裝置的 topic；裝置只訂閱自身 command topic，只發布自身 telemetry/ack topic。
- Topic 基線：`smarthome/v1/devices/{deviceId}/commands`、`.../acks`、`.../telemetry`、`.../availability`。不得把個人資料或憑證放進 topic；以 JSON schema version 與 correlation/command ID 關聯訊息。
- QoS 1 用於 command/ack/telemetry 起始基線；consumer 必須依 command ID 去重。retain 僅限 availability/非敏感最後狀態；控制命令不得 retain。命令含 `expiresAt`，重連後過期命令不可執行。
- TLS/裝置唯一憑證為正式環境要求；ESP8266 TLS 記憶體／憑證更新能力依實際模組、Core 與 broker 測試。若裝置資源不足以符合安全基線，需改用可信網關或升級硬體，不得默默降級成公開明文 MQTT。配對、憑證輪替、撤銷、OTA 簽章與安全啟動能力需依實際板型確認。
- 裝置離線時命令維持 queued/expired，不回報成功；遙測記錄 device timestamp 與 server received timestamp，伺服器不可直接信任裝置時間。

## 8. 使用者權限設計（RBAC + scope）

| 角色 | Warehouse scope | Smart Home scope | 平台管理 |
|---|---|---|---|
| Platform Admin | 不自動取得業務資料權限 | 不自動取得業務資料權限 | 使用者、角色設定、健康狀態；敏感操作需 audit |
| Warehouse Admin | 指定倉庫完整管理 | 無 | 無 |
| Warehouse Operator | 掃描、收貨/出貨/盤點操作 | 無 | 無 |
| Warehouse Viewer | 指定倉庫唯讀 | 無 | 無 |
| Home Admin | 無 | 指定 home 管理成員、裝置、控制與設定 | 無 |
| Home Member | 無 | 指定 home 查看狀態及允許的控制 | 無 |
| Home Viewer | 無 | 指定 home 唯讀 | 無 |
| Device Principal | 無 | 僅自身 device ID/topic | 無人類登入能力 |

- Role assignment 必須有 `module` 與 scope（warehouseId/homeSiteId）；每一筆 API 請求在 server 端檢查 module permission + resource scope。前端隱藏按鈕不構成授權。
- 預設拒絕；跨模組角色不繼承。Platform Admin 不代表倉庫／家庭 owner；緊急支援採限時、理由、稽核的 break-glass 流程（後續需求確認）。
- NFC tag 僅定位 Warehouse 資源，不能授予權限或代替登入。裝置 service identity 與人類 user identity 分離。

## 9. 安全性設計
- **傳輸/周界**：瀏覽器到 API 強制 HTTPS；MQTT TLS；限制 CORS origins、請求大小、速率、header/body timeout；反向代理拒絕直連內部服務。
- **認證**：優先 OIDC Authorization Code + PKCE（需選身份提供者）；短效 access token，refresh token 安全儲存與輪替；瀏覽器避免 localStorage 長期存 bearer token，採 BFF/HttpOnly Secure SameSite cookie 時加 CSRF 防護。ESP8266 使用獨立裝置憑證，不共用使用者 token。
- **授權**：每個請求 server side RBAC + scope + resource ownership；IDOR 測試；service 帳號最小權限；migration 使用獨立 DB owner，runtime DB 帳號不具 DDL 權限。
- **資料**：密碼／token／Wi-Fi key 不入 Git、log、telemetry；`.env` 本機、正式 secrets manager；NFC UID 最小化儲存（HMAC fingerprint + key rotation；不得視為秘密）；個資與保留期限待需求定義；資料庫加密與備份金鑰管理依部署平台設定。
- **API/輸入**：Pydantic schema 嚴格驗證；SQLAlchemy 參數化；輸出最小化；分頁上限；Content-Type/size 檢查；Problem Details 不回 stack trace；上傳功能若有再建立獨立掃毒規格。
- **瀏覽器/PWA**：CSP、HSTS、安全 cookie、依賴鎖定與掃描；service worker 僅快取靜態資產與可公開內容，禁止快取認證回應及個資 API；IndexedDB 對本機使用者／XSS 仍可讀，不當作加密邊界。
- **事件/稽核**：稽核登入、權限變更、庫存調整、NFC 對應變更、設備控制、憑證輪替；append-only、actor、scope、correlation ID、時間、結果；不記錄 secret 或完整敏感 payload。
- **供應鏈/韌體**：鎖定依賴、審查更新；韌體建置產物與版本可追溯；OTA 必須驗證簽章/版本與回復策略後才開放；MQTT ACL 每裝置最小 topic 權限。
- **復原**：PostgreSQL 備份/還原演練、migration 向前相容部署策略；設備撤銷與 broker credential rotation runbook 待部署階段補齊。

## 10. 專案開發時程（建議 8 週，單人全職估算）

| 週次 | 階段 | 交付物／完成條件 |
|---|---|---|
| 1 | 需求與風險確認 | NFC reader/ESP8266/感測器/角色/部署決策；用例、驗收條件、威脅模型、ADR 核准 |
| 2 | 工程底座 | React+TS+Vite app shell、FastAPI 分層、SQLAlchemy/Alembic、PostgreSQL、本機環境與 CI quality gates；無業務重複 |
| 3 | 共用平台能力 | OIDC/授權模型、scope middleware、Problem Details、audit/outbox、API contract/OpenAPI、測試 harness |
| 4 | Warehouse 核心垂直切片 | 倉庫/商品/庫存 ledger 與 NFC adapter 的首個端到端流程；單一 Warehouse 商品與庫存實作 |
| 5 | Warehouse 離線 | IndexedDB schema/outbox、push/pull、去重/衝突 UI、斷線/重試與同步測試 |
| 6 | Smart Home 垂直切片 | Home/site/device、MQTT broker ACL、ESP8266 PlatformIO smoke test、command/ack/telemetry 流程 |
| 7 | 安全/整合/韌體韌性 | 裝置憑證輪替/撤銷方案、斷網/過期命令、跨模組權限、備份還原及安全測試 |
| 8 | Beta 驗收與文件 | E2E、可觀測性、runbook、使用者文件、缺陷修正與 go/no-go 清單；不自動部署 |

估算依賴需求在第 1 週能決策且實際 reader/boards 可取得；硬體採購、身份提供者選擇、法規或部署審查會延長時程。每週結束需由使用者確認驗收；本時程不授權發布或部署。

## 架構衝突檢查

| 檢查項 | 結果 | 處置 |
|---|---|---|
| 單一共用後端 vs 業務獨立 | 無衝突 | 單一 FastAPI deployment；分 route/package/schema/migration owner |
| 商品／庫存重複 | 已避免 | 僅 `warehouse` 擁有商品與庫存；Smart Home 無複製模型 |
| 共用身分與模組 scope | 無衝突 | 共用 user/role primitives，角色 assignment 綁 module + scope |
| IndexedDB 離線與庫存一致性 | 可控風險 | append-only operation/ledger、idempotency、version/conflict；不得離線覆寫 balance |
| 離線操作與實體設備安全 | 已明確限制 | 不將離線控制命令自動排隊執行；命令逾時失效 |
| MQTT 至 ESP8266 安全 | 硬體待驗證 | TLS/獨立憑證為正式門檻；能力不足時用可信 gateway 或換硬體，不降級明文 |
| NFC 瀏覽器相容性 | 待設備確認 | Adapter 支援 Web NFC/USB-HID/local bridge，不假設單一 reader/API |
| 固定技術與既有提案 | 已對齊 | 採用 React、TypeScript、Vite、Python、FastAPI、PostgreSQL、SQLAlchemy、Alembic、IndexedDB、PWA、PlatformIO、Arduino Framework |

**結論**：架構層級沒有必須改變固定技術或合併業務模型的衝突。架構文件及共用 FastAPI 工程底座已就緒；實作業務功能前仍需確認 NFC reader、裝置板型/感測器、OIDC provider、資料保留/庫存負數規則與部署目標。後端依賴已安裝在專案 `.venv`；未發布/部署。

## 參考規範與限制
- HTTP API Problem Details 採現行 [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html)，此規格已取代 RFC 7807。
- ESP8266 TLS 與 MQTT 能力須以選定的 Arduino Core、client library、module 與 broker 實機驗證；Espressif 文件指出 ESP8266 TLS 連線可能受記憶體限制，參考 [ESP-TLS FAQ](https://docs.espressif.com/projects/esp-faq/en/latest/software-framework/protocols/esp-tls.html)。故本設計將 TLS 列為正式環境安全門檻，能力不足時使用可信 gateway 或更換硬體。
