# 統一後端 API 通訊規格

## 原則
- Warehouse 與 Smart Home 呼叫同一 FastAPI origin 與同一版本化 API；以模組路徑維持 domain 邊界，不做兩套 backend。
- Base path `/api/v1`；HTTPS only；UTF-8 JSON；所有時間 UTC ISO-8601；主鍵 UUID；數值型庫存避免浮點誤差。
- OpenAPI 由 FastAPI 產生；正式 contract 變更需更新 schema、文件及 contract tests。破壞性變更使用新主版本路徑。
- 認證採 OIDC access token 或同等受控方案；授權每次於 server side 執行，不能只依賴 client 傳來的 scope。
- 錯誤採 [RFC 9457 Problem Details](https://www.rfc-editor.org/rfc/rfc9457.html)：標準欄位為 `type,title,status,detail,instance`，可擴充安全的 `code,traceId,errors`；不得包含 stack trace/secret。

## 共通 HTTP 慣例

| 項目 | 規格 |
|---|---|
| Authentication | `Authorization: Bearer <access-token>`；若採 BFF cookie，使用 `Secure; HttpOnly; SameSite` 並加 CSRF token |
| Idempotency | 會造成狀態改變的請求使用 `Idempotency-Key: <UUID>`；伺服器以 user + route + key 去重，保存結果 |
| Concurrency | 可編輯資源回 `ETag`/`version`；更新傳 `If-Match` 或 `expectedVersion`，不符回 409 |
| Pagination | `limit` 預設 50、最大 100；`cursor` 不透明；回 `{items,nextCursor}` |
| Correlation | 接受/回傳 `X-Correlation-ID`；伺服器生成並在 audit/log 關聯 |
| Timeouts | client timeout 需有限；長時間工作使用 202 + operation/command ID 查狀態 |
| Status | 200 查詢/更新、201 建立、202 已接受非同步工作、204 無 body、400 格式錯、401 未認證、403 無權限、404 不存在或不可見、409 衝突、422 schema/domain 驗證、429 限流、5xx 伺服器錯誤 |

## API 分區

| Method/path | 用途 | 權限/備註 |
|---|---|---|
| `GET /api/v1/health/live` | process liveness | 不含敏感資訊 |
| `GET /api/v1/health/ready` | dependency readiness | 僅內部健康檢查或安全遮罩 |
| `GET /api/v1/me` | 目前主體與可用模組/scope | 只列授權資訊 |
| `GET /api/v1/warehouse/warehouses` | 列出可存取倉庫 | `warehouse.read` |
| `GET /api/v1/warehouse/warehouses/{warehouseId}/products` | 商品查詢 | Warehouse domain owner；不供 Smart Home 使用 |
| `POST /api/v1/warehouse/warehouses/{warehouseId}/scans` | NFC scan/手動 scan event | `warehouse.scan`; idempotent；tag 不能自行授權 |
| `POST /api/v1/warehouse/warehouses/{warehouseId}/stock-movements` | 收貨/出貨/盤點差異等 ledger entry | `warehouse.stock.write`; idempotency + audit + expected rules |
| `GET /api/v1/warehouse/warehouses/{warehouseId}/stock` | 庫存查詢 | `warehouse.stock.read`; cursor pagination |
| `GET /api/v1/smart-home/sites` | 可存取 home sites | `home.read` |
| `GET /api/v1/smart-home/sites/{siteId}/devices` | 裝置清單/狀態摘要 | `home.device.read` |
| `POST /api/v1/smart-home/devices/{deviceId}/commands` | 建立控制命令 | `home.device.control`; 回 202 `{commandId,status:"accepted"}` |
| `GET /api/v1/smart-home/commands/{commandId}` | 查命令結果 | scope 驗證；status queued/sent/succeeded/failed/expired |
| `GET /api/v1/smart-home/devices/{deviceId}/telemetry` | 歷史遙測 cursor query | `home.telemetry.read`; 範圍/資料量限制 |
| `POST /api/v1/sync/push` | 上傳離線操作 batch | user/scope 重驗；逐筆結果；最多 100 筆起始值 |
| `GET /api/v1/sync/pull?module=warehouse&cursor=...` | 拉取變更 | module 限定、cursor 綁 principal/scope |

WebSocket/SSE 不列入首版必要 API；如即時狀態需求成立，先確認部署 proxy、認證與重連設計，再加入獨立 ADR。ESP8266 不呼叫人類 Web API 控制端點。

## 請求/回應範例

### 發送控制命令
```http
POST /api/v1/smart-home/devices/8b1b.../commands
Authorization: Bearer <token>
Idempotency-Key: a7c3...
Content-Type: application/json
```
```json
{"commandType":"relay.set","payload":{"channel":1,"value":true},"expiresAt":"2026-12-07T10:30:00Z"}
```
```json
{"commandId":"6e8a...","status":"accepted","createdAt":"2026-12-07T10:25:00Z"}
```
回應只代表後端接受/持久化，不代表 relay 已動作。前端用 GET 查詢最終結果；expire 後不得重新執行。

### Sync push
```json
{
  "module":"warehouse",
  "operations":[
    {"operationId":"31c2...","aggregateType":"stock-movement","aggregateId":"8b1b...","operationType":"stock.adjust","schemaVersion":1,"baseVersion":12,"clientCreatedAt":"2026-12-07T10:20:00Z","payload":{"delta":-2,"reason":"cycle-count"}}
  ]
}
```
```json
{"results":[{"operationId":"31c2...","status":"applied","serverVersion":13,"serverReceivedAt":"2026-12-07T10:25:00Z"}]}
```
每筆 status 為 `applied | duplicate | conflict | rejected`；conflict/rejected 帶機器可判斷 code 與可安全顯示的摘要，不回傳超出使用者權限的 server record。

## MQTT 契約摘要
- Broker 只供 Smart Home service 與裝置使用；topic/schema/QoS/ACL 詳見 [SYSTEM_ARCHITECTURE.md](./SYSTEM_ARCHITECTURE.md) ESP8266 節。
- MQTT message 必含 `schemaVersion`、`messageId`、`deviceId`、`occurredAt`/`expiresAt`（依類型）、`correlationId`；payload 嚴格依 device capability schema 驗證。
- 訊息不得帶 access token、Wi-Fi 密碼、個人資料或不必要的自由文字。
