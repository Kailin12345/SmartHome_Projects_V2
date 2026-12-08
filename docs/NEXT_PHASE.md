# 下一階段：需求與工具鏈確認

## 目的
架構衝突檢查已完成，確認單一 FastAPI/PostgreSQL 共用平台可承載兩個獨立 domain，且沒有商品／庫存重複。下一階段先鎖定影響 API、資料模型與硬體安全的需求，再建立工程底座；不在需求未定前實作產品業務功能。

## 需決策項目

| 項目 | 需要確認 | 對架構的影響 |
|---|---|---|
| Warehouse NFC | Reader 型號、USB-HID/PCSC/瀏覽器可讀方式；tag 綁商品或資產；UID 格式 | Frontend adapter、本機 bridge、tag mapping 與隱私策略 |
| Warehouse 規則 | 多倉庫、SKU 唯一範圍、計量單位、負庫存允許與盤點核准流程 | DB constraints、庫存 ledger 與離線衝突政策 |
| ESP8266 | 開發板型號、Arduino Core/PlatformIO 版本、接線、感測器/致動器 | firmware pin map、訊息 schema、TLS 實機測試 |
| Smart Home | site/room/device 關係、控制項目、故障安全狀態、是否需即時推播 | domain model、命令驗收、WebSocket/SSE ADR |
| 帳號 | OIDC provider、是否只單一家庭/組織、邀請與帳號復原 | 登入流程、user subject、RBAC 與 scope |
| 部署 | 本機/NAS/雲端、DNS/TLS、備份、可用性、網路隔離 | 本機服務編排、secret store、監控/復原 runbook |
| 資料治理 | telemetry retention、NFC UID 保留、稽核保留、刪除/匯出需求 | schema index/partition、清除工作與權限 |

## 本機工具鏈確認清單
- 已知：Git 2.55.0；Python 3.12.7；Node.js 26.13.1 / npm 11.20.0。
- 待裝或確認：Node.js LTS、PostgreSQL server/client、PlatformIO Core、ESP8266 Arduino platform、NFC reader driver。
- Docker 不作為必要條件；若使用者希望容器化再加入 Compose 設定。
- 後端 Python 套件範圍與鎖定檔已建立；Frontend/firmware 套件、完整 CI 與服務編排待相應元件開始時建立。不猜測使用者憑證、不設定全域 Git 身分、不新增 Git remote。

## 下一階段完成條件
1. 上表需求由使用者確認或標記為暫定假設，並記錄 ADR/驗收條件。
2. 實際 NFC reader 與 ESP8266 板型能完成相容性/安全能力驗證，或明確選擇 gateway/替代硬體。
3. 後端已有可重現安裝流程、pytest 與環境文件；Frontend/firmware 的品質命令在其工程底座階段補齊。
4. 只有完成以上條件後，才開始第一個業務垂直切片；Warehouse 商品/庫存維持單一實作。

架構設計與後端工程底座已完成；後端已有 Health Check/API 文件及 pytest 測試。尚未建立 Warehouse/Smart Home 業務功能；下一階段先確認硬體、身份與庫存政策，再建立其餘元件底座。
