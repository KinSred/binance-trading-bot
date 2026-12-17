[English](README.md) | [Tiếng Việt](README.vi.md)

# EzQuant

*Thuộc hệ sinh thái [EzManager](https://ezmanager.info.vn/) · trước đây là `binance-trading-bot`*

[![Phiên bản](https://img.shields.io/badge/phi%C3%AAn%20b%E1%BA%A3n-v1.2.0-ca8a04)](CHANGELOG.md)
[![Hệ sinh thái](https://img.shields.io/badge/EzManager-Ecosystem-1d4ed8)](https://ezmanager.info.vn/)
[![Giấy phép: MIT](https://img.shields.io/badge/gi%E1%BA%A5y%20ph%C3%A9p-MIT-047857)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688)](app/main.py)
[![CI](https://github.com/KinSred/ez-quant/actions/workflows/ci.yml/badge.svg)](https://github.com/KinSred/ez-quant/actions/workflows/ci.yml)

EzQuant là hệ thống giao dịch thuật toán, kiểm soát rủi ro, phòng kiểm thử lịch sử (Backtesting Lab) và bảng điều khiển giám sát ưu tiên an toàn, tương thích Binance Spot (thuộc hệ sinh thái [EzManager](https://ezmanager.info.vn/)).

Bạn có thể chạy ngay ở Chế Độ Mô Phỏng Paper không cần cấu hình (`APP_DEMO_MODE=true`) hoặc kết nối PostgreSQL 15 và Redis 7 qua tầng điều khiển hợp nhất. Dự án kết hợp bộ chiến lược EMA/RSI/ATR tùy chỉnh tham số, giới hạn rủi ro cứng bằng kiểu `Decimal`, bộ AI đánh giá lệnh xuất cấu trúc fail-closed trên OpenAI SDK, phân quyền RBAC cấp máy chủ, chỉ số Prometheus, luồng cập nhật SSE, cảnh báo webhook và bảng điều khiển web song ngữ (`EN | VI`) phục vụ trực tiếp từ FastAPI. Định tuyến đặt lệnh tiền thật mặc định luôn bị khóa (`LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`).

![Bảng điều khiển giao diện tối tiếng Việt của EzQuant với nhận diện Q1 Sovereign Gold](docs/screenshots/dashboard-vi.png)

## Tính năng chính

- **Chế độ Mô Phỏng Paper & Tầng điều khiển hợp nhất**: Khởi chạy cục bộ mà không cần PostgreSQL, Redis hay khóa API Binance. `TradingControlBackend` (`app/services/control_service.py`) tự động điều hướng `/health` và `/api/v1/dashboard/*` tới `DemoControlBackend` khi `APP_DEMO_MODE=true` và `PostgresControlBackend` khi `APP_DEMO_MODE=false`. Chế độ Paper chạy trực tiếp `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter` và `ReconciliationService` trên `BTCUSDT`, `ETHUSDT` và `SOLUSDT` (`15m`, `1h`, `4h`), kèm tùy chọn kéo giá Spot công khai chỉ đọc qua `PublicMarketDataClient` (**Đồng bộ giá thật**).
- **Phòng Kiểm Thử Lịch Sử (Backtest Lab qua CLI, API & Web UI)**: Tái sử dụng trực tiếp `IndicatorEngine`, `StrategyRegistry` và `RiskEngine` trên bộ nến mô phỏng ngoại tuyến tất định (`source="synthetic"`) hoặc nến công khai chỉ đọc từ Binance (`source="public"`, `/api/v3/klines` có cơ chế dự phòng sạch khi mất mạng). Tính bằng kiểu `Decimal` các chỉ số Tổng lợi nhuận, Lãi/Lỗ ròng, Tỷ lệ thắng, Hệ số lợi nhuận (Profit Factor), Sụt giảm tối đa, Tỷ số Sharpe, Kỳ vọng lệnh, R trung bình, Đường cong vốn Canvas HiDPI và Sổ lệnh kiểm thử từ `main.py backtest`, `POST /api/v1/dashboard/backtest` hoặc tab **Kiểm thử lịch sử**.
- **Kho đăng ký chiến lược tùy chỉnh & chuỗi chỉ báo tất định**: Tính `EMA(20)`, `EMA(50)`, `RSI(14)` và `ATR(14)` trên nến đã đóng bằng số thập phân `Decimal`. `StrategyRegistry` (`app/strategy/registry.py`) cho phép tùy chỉnh `ema_fast`, `ema_slow`, `rsi_min`, `rsi_max`, `stop_atr_mult` và `target_rr` (mặc định tất định `20/50/50/68/1.5/2.0`) và công bố cấu hình qua `GET /api/v1/dashboard/strategies`.
- **Bộ máy rủi ro cứng, Kill Switch & luồng Worker hoàn chỉnh**: Áp dụng giới hạn `0.25%` rủi ro mỗi lệnh, khóa lỗ ngày `1.0%`, ngưỡng Kill Switch sụt giảm tổng `5.0%`, tỷ trọng vị thế tối đa `10.0%`, cắt lỗ `1.5x ATR`, tỷ lệ lợi nhuận/rủi ro mục tiêu `2.0:1` và chỉ giao dịch Spot `1x` chiều mua (long-only). Mở lại Kill Switch yêu cầu nhập chính xác chuỗi `I CONFIRM RESET`. `MarketDataWorker` (`app/worker.py`) đọc `PositionContext` đang mở từ PostgreSQL, đánh giá tín hiệu qua bộ AI, rồi chuyển kết luận xác nhận (`confidence >= 0.65`) sang `ApplicationRiskService` để tính khối lượng và lưu đề xuất `PENDING_APPROVAL` cùng nhật ký kiểm toán.
- **AI đánh giá lệnh theo cơ chế fail-closed**: `OpenAIReviewerClient` (`app/ai/client.py`) gọi trực tiếp phương thức đầu ra có cấu trúc của OpenAI SDK (`client.responses.parse(..., text_format=AIReviewerOutput, store=False)`) kèm ngữ cảnh chỉ báo (`close`, `ema20`, `ema50`, `rsi14`, `atr14`). Khi chưa cấu hình `OPENAI_API_KEY`, worker dùng `FailClosedNoKeyReviewerClient` (`ABSTAIN` -> `HOLD`). Bộ đánh giá AI không nhận khóa API sàn và không thể sửa khối lượng của Risk Engine.
- **Phân quyền RBAC cấp máy chủ & khóa an toàn thực thi**: Duy trì mặc định `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED` và `HUMAN_APPROVAL_REQUIRED=true`. Khi `APP_DEMO_MODE=false` hoặc `ENVIRONMENT=production`, hệ thống từ chối khởi động nếu `SECRET_KEY` vẫn là chuỗi mẫu hoặc ngắn hơn 32 ký tự. `app/api/auth.py` suy diễn quyền hoàn toàn ở phía máy chủ bằng so sánh thời gian hằng số với `TRADER_API_KEY` (`["TRADER"]`) và `RISK_MANAGER_API_KEY` (`["TRADER", "RISK_MANAGER"]`), ngăn chặn leo thang đặc quyền qua header `X-Operator-Roles`. Kiểm tra tĩnh AST chặn `POST/DELETE /api/v3/order` trong `app/execution/gateway.py`, và `POST /api/v1/admin/proposals/{proposal_id}/approve` thẩm định lại đề xuất trên dữ liệu PostgreSQL mới nhất.
- **Giám sát Prometheus, luồng SSE & cảnh báo Webhook**: Xuất chỉ số chuẩn Prometheus tại `GET /metrics` (`text/plain; version=0.0.4`), đẩy cập nhật thời gian thực qua Server-Sent Events (`GET /api/v1/dashboard/stream`) kèm dự phòng polling, và gửi cảnh báo bất đồng bộ qua Telegram, Discord hoặc Webhook JSON (`app/notifications/webhooks.py`) với giới hạn chờ 5 giây và ẩn khóa bí mật trong log.
- **Bảng điều khiển Web song ngữ tích hợp sẵn**: Phục vụ trực tiếp tại `/` và `/dashboard` không cần bước build frontend. Hỗ trợ chuyển `EN | VI` tức thì, giao diện Tối/Sáng, biểu đồ nến Canvas HiDPI kèm đường EMA20/EMA50 và mức Vào lệnh/SL/TP, dải chỉ báo RSI(14)/ATR(14) đồng bộ, tab Kiểm thử lịch sử, hàng đợi phê duyệt lệnh, sổ vị thế, đối soát sổ cái và nhật ký kiểm toán.

## Ảnh chụp màn hình

### Phòng Kiểm Thử Lịch Sử (Đường cong vốn, Chỉ số KPI & Sổ lệnh)

![Tab Kiểm thử lịch sử của EzQuant hiển thị tham số, thẻ KPI, đường cong vốn và nhật ký giao dịch](docs/screenshots/backtest-lab-en.png)

| Giao diện sáng (Tiếng Anh) | Giao diện tối (Tiếng Anh) |
| --- | --- |
| ![Giao diện sáng tiếng Anh của EzQuant](docs/screenshots/dashboard-light-en.png) | ![Giao diện tối tiếng Anh của EzQuant](docs/screenshots/dashboard-en.png) |

| AI đánh giá lệnh & hàng đợi phê duyệt | Giao diện di động (390px, Tiếng Việt) |
| --- | --- |
| ![Bảng AI đánh giá lệnh của EzQuant](docs/screenshots/ai-reviewer-en.png) | <img src="docs/screenshots/dashboard-mobile-vi.png" alt="Giao diện di động tiếng Việt của EzQuant" width="320" /> |

## Kiến trúc tổng quan

```mermaid
flowchart LR
    Market["Dữ liệu thị trường (Demo Simulator, Binance Testnet WS/REST, Nến công khai chỉ đọc)"] --> Ind["IndicatorEngine (EMA20, EMA50, RSI14, ATR14)"]
    Ind --> Strat["StrategyRegistry (Quy tắc EMA/RSI tùy chỉnh)"]
    Strat --> Backtest["BacktestEngine (CLI + API + Đường cong vốn)"]
    Strat --> AI["AI Trade Reviewer (OpenAI responses.parse / Fail-Closed HOLD)"]
    AI --> Risk["RiskEngine & Kill Switch (Định cỡ Decimal & Khóa sụt giảm)"]
    Risk --> Queue["Hàng đợi phê duyệt (RBAC cấp máy chủ)"]
    Queue --> Exec["Chuỗi thực thi (Preflight, Chống trùng, State Machine, Đối soát)"]
    Exec --> Backend["TradingControlBackend (DemoControlBackend / PostgresControlBackend)"]
    Backend --> API["Máy chủ FastAPI (/api/v1/dashboard, /api/v1/admin, /stream, /metrics, /docs)"]
    Backend --> Alerts["WebhookNotifier (Telegram, Discord, Webhook JSON)"]
    API --> UI["Bảng điều khiển Web song ngữ & Kiểm thử lịch sử (EN / VI)"]
```

## Khởi chạy nhanh (Chế độ Mô Phỏng Paper)

### Yêu cầu môi trường

- Python `3.12+`
- Trình quản lý gói [`uv`](https://docs.astral.sh/uv/)

### Cài đặt và chạy

```bash
git clone https://github.com/KinSred/ez-quant.git
cd ez-quant
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Bạn cũng có thể khởi chạy bằng công cụ CLI đi kèm:

```bash
uv run python main.py --demo
```

Biến `APP_DEMO_MODE=true` được bật sẵn mặc định. Sau khi Uvicorn khởi chạy, mở các đường dẫn sau trên máy cục bộ:

- Bảng điều khiển Web & Kiểm thử lịch sử: `http://127.0.0.1:8000/` (hoặc `/dashboard`)
- Tài liệu OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- Kiểm tra trạng thái JSON: `http://127.0.0.1:8000/health` (hoặc `/api/v1/health`)
- Chỉ số Prometheus: `http://127.0.0.1:8000/metrics`

Trên bảng điều khiển, nhấn **Tiến +1 nến** hoặc bật **Tự động chạy** để sinh thêm nến mô phỏng, nhấn **Đồng bộ giá thật** để lấy giá Spot công khai chỉ đọc từ Binance vào sổ cái Paper, mở tab **Kiểm thử lịch sử** để chạy kiểm định tham số, duyệt hoặc từ chối đề xuất giao dịch, chạy đối soát và thử các nút tạm dừng cùng Kill Switch.

### Chạy công cụ kiểm thử lịch sử CLI

Chạy kiểm định ngoại tuyến tất định hoặc lấy nến công khai chỉ đọc của Binance trực tiếp từ dòng lệnh:

```bash
# Bộ dữ liệu mô phỏng tất định ngoại tuyến (không cần kết nối mạng)
uv run python main.py backtest --symbol BTCUSDT --timeframe 1h --bars 300 --source synthetic

# Nến công khai chỉ đọc của Binance kèm tham số EMA/RSI/R:R tùy chỉnh và xuất JSON
uv run python main.py backtest --symbol ETHUSDT --timeframe 4h --bars 250 --source public --ema-fast 18 --ema-slow 48 --target-rr 2.2 --json
```

## Triển khai đầy đủ (Docker, PostgreSQL & Redis)

File `docker-compose.yml` khởi tạo PostgreSQL 15, Redis 7, dịch vụ chạy một lần `migrate` (`alembic upgrade head`), dịch vụ FastAPI `api` và dịch vụ chạy nền `worker` (`api` và `worker` chỉ khởi chạy sau khi `migrate` hoàn tất). Các thiết lập `--reload` và gắn thư mục mã nguồn cho môi trường phát triển được tách riêng vào `docker-compose.override.yml`:

```bash
cp .env.example .env
docker compose up --build -d
```

Khi chạy ở chế độ gần production không kèm file override phát triển, đặt `APP_DEMO_MODE=false`, cấu hình chuỗi `SECRET_KEY` tối thiểu 32 ký tự cùng `TRADER_API_KEY` và `RISK_MANAGER_API_KEY`, rồi chạy rõ `-f docker-compose.yml`:

```bash
docker compose -f docker-compose.yml up --build -d
```

Để chạy migration Alembic hoặc khởi động worker dữ liệu thị trường cục bộ kết nối tới PostgreSQL và Redis:

```bash
uv run alembic upgrade head
uv run python -m app.worker
```

Dừng toàn bộ dịch vụ bằng lệnh:

```bash
docker compose down
```

## Tài liệu API

### Các endpoint hệ thống và bảng điều khiển

| Phương thức | Đường dẫn | Chức năng |
| --- | --- | --- |
| `GET` | `/`, `/dashboard` | Phục vụ Bảng điều khiển Web song ngữ và Phòng kiểm thử lịch sử |
| `GET` | `/docs`, `/redoc` | Tài liệu tương tác OpenAPI và ReDoc |
| `GET` | `/health`, `/api/v1/health` | Phiên bản dịch vụ, trạng thái khóa thực thi, tạm dừng và Kill Switch |
| `GET` | `/metrics` | Xuất chỉ số theo chuẩn văn bản Prometheus (`0.0.4`) cho HTTP và giao dịch |
| `GET` | `/api/v1/dashboard/overview` | Tổng tài sản, lãi/lỗ, mức sụt giảm, giá cặp tiền và trạng thái bot |
| `GET` | `/api/v1/dashboard/candles` | Nến OHLCV đã đóng, chuỗi EMA20/EMA50/RSI14/ATR14 và tín hiệu hiện tại |
| `GET` | `/api/v1/dashboard/orders` | Vị thế mở/đã đóng, đề xuất chờ duyệt và lệnh thực thi |
| `GET` | `/api/v1/dashboard/reviews` | Kết luận của AI Trade Reviewer và cấu hình cơ chế fail-closed |
| `GET` | `/api/v1/dashboard/risk` | Chính sách rủi ro, thước đo sụt giảm, circuit breaker, cảnh báo và nhật ký kiểm toán |
| `GET` | `/api/v1/dashboard/strategies` | Danh sách chiến lược đã đăng ký và siêu dữ liệu tham số tùy chỉnh |
| `POST` | `/api/v1/dashboard/backtest` | Chạy kiểm thử lịch sử (dữ liệu `synthetic` hoặc nến `public` chỉ đọc) |
| `GET` | `/api/v1/dashboard/stream` | Luồng Server-Sent Events (SSE) cập nhật tổng quan bảng điều khiển |
| `POST` | `/api/v1/dashboard/market/sync-public` | Đồng bộ giá Spot chế độ Paper từ nguồn giá công khai chỉ đọc của Binance |
| `POST` | `/api/v1/dashboard/controls/pause` | Tạm dừng đánh giá tín hiệu và xác thực lệnh mới |
| `POST` | `/api/v1/dashboard/controls/resume` | Tiếp tục luồng xử lý sau khi tạm dừng |
| `POST` | `/api/v1/dashboard/controls/kill-switch/activate` | Kích hoạt Kill Switch bền vững (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/controls/kill-switch/reset` | Đặt lại Kill Switch bằng chuỗi xác nhận `I CONFIRM RESET` (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/proposals/{id}/approve` | Phê duyệt đề xuất sau khi kiểm tra lại bằng Risk Engine |
| `POST` | `/api/v1/dashboard/proposals/{id}/reject` | Từ chối đề xuất và ghi lý do vào nhật ký kiểm toán |
| `POST` | `/api/v1/dashboard/simulate/tick` | Tiến nến mô phỏng thêm `1-10` nhịp (chỉ hoạt động khi `APP_DEMO_MODE=true`) |
| `POST` | `/api/v1/dashboard/simulate/reset` | Đặt lại trạng thái mô phỏng về mốc ban đầu (chỉ hoạt động khi `APP_DEMO_MODE=true`) |
| `POST` | `/api/v1/dashboard/reconcile` | Chạy đối soát số dư và sổ lệnh |

Các endpoint quản trị lưu trên PostgreSQL cũng được gắn dưới `/api/v1/admin/*` (`/risk/status`, `/risk/decisions`, `/proposals`, `/proposals/{proposal_id}`, `/proposals/{proposal_id}/approve`, `/proposals/{proposal_id}/reject`, `/bot/kill`, `/bot/kill/reset`, `/bot/pause`, `/bot/resume`, `/audit-events`, `/alerts`). Khi `APP_DEMO_MODE=false`, mọi endpoint thay đổi trạng thái đều xác thực `X-API-Key` theo thời gian hằng số với khóa phân quyền cấp máy chủ (`TRADER_API_KEY` hoặc `RISK_MANAGER_API_KEY`, hoặc khóa dự phòng tối thiểu quyền `TRADER` bằng `SECRET_KEY` nếu chưa đặt khóa riêng) cùng header `X-Operator-Id`. Header `X-Operator-Roles` phía client không thể nâng quyền từ `TRADER` lên `RISK_MANAGER`.

## Cấu hình và biến môi trường

Xem đầy đủ cấu trúc cấu hình tại [`.env.example`](.env.example) và [`app/config/settings.py`](app/config/settings.py).

| Biến môi trường | Mặc định | Mô tả |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Môi trường chạy (`development`, `staging`, `production`) |
| `APP_DEMO_MODE` | `true` | Bật Chế độ Mô Phỏng Paper cục bộ, không cần DB hay khóa sàn |
| `APP_PAPER_LIVE_FEED` | `false` | Tùy chọn bật nhận diện nguồn giá công khai chỉ đọc trong chế độ Paper |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | Địa chỉ và cổng lắng nghe của Uvicorn |
| `DEMO_INITIAL_EQUITY` | `25000.0` | Số vốn paper ban đầu (USDT) cho phiên mô phỏng |
| `EXECUTION_MODE` | `DISABLED` | Cổng thực thi (`DISABLED` hoặc `VALIDATION_ONLY`; chặn chế độ giao dịch thật lúc khởi động) |
| `LIVE_TRADING_ENABLED` | `false` | Khóa cứng ở giá trị `false` theo cơ chế an toàn của bản `v1.2.0` |
| `HUMAN_APPROVAL_REQUIRED` | `true` | Bắt buộc người vận hành duyệt trước khi tạo ý định thực thi |
| `ALLOW_LEVERAGE` / `ALLOW_SHORT` | `false` / `false` | Ràng buộc chỉ giao dịch Spot `1x` chiều mua |
| `RISK_PER_TRADE_PCT` | `0.25` | Tỷ lệ vốn rủi ro tối đa cho mỗi lệnh (%) |
| `MAX_DAILY_LOSS_PCT` | `1.0` | Ngưỡng lỗ tối đa trong ngày trước khi tự động khóa (%) |
| `MAX_TOTAL_DRAWDOWN_PCT` | `5.0` | Ngưỡng sụt giảm tổng kích hoạt Kill Switch (%) |
| `MAX_POSITION_VALUE_PCT` | `10.0` | Tỷ trọng tối đa của một vị thế trên tổng tài sản (%) |
| `MAX_OPEN_POSITIONS` | `1` | Số vị thế Spot tối đa được mở cùng lúc |
| `STOP_ATR_MULTIPLIER` | `1.5` | Hệ số nhân `ATR(14)` tính mức cắt lỗ |
| `MINIMUM_REWARD_RISK` | `1.5` | Tỷ lệ lợi nhuận/rủi ro tối thiểu được chấp nhận |
| `TARGET_REWARD_RISK_RATIO` | `2.0` | Tỷ lệ lợi nhuận/rủi ro mục tiêu để đặt chốt lời |
| `AI_MINIMUM_CONFIDENCE` | `0.65` | Độ tin cậy tối thiểu của AI trước khi tự động chuyển về `HOLD` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_SERVER` / `POSTGRES_PORT` / `POSTGRES_DB` | `postgres` / `postgres` / `localhost` / `5432` / `trading_bot` | Thông số kết nối PostgreSQL (cần khi `APP_DEMO_MODE=false`) |
| `REDIS_URL` | `redis://localhost:6379/0` | Đường dẫn Redis dùng cho khóa sửa khoảng trống nến của worker |
| `BINANCE_REST_BASE_URL` | `https://testnet.binance.vision` | Địa chỉ REST của Binance Spot Testnet (kiểm tra lúc khởi động) |
| `BINANCE_WS_STREAM_BASE_URL` | `wss://stream.testnet.binance.vision/ws` | Địa chỉ WebSocket luồng dữ liệu Binance Spot Testnet |
| `BINANCE_WS_API_BASE_URL` | `wss://ws-api.testnet.binance.vision/ws-api/v3` | Địa chỉ WebSocket API Binance Spot Testnet |
| `PUBLIC_MARKET_DATA_BASE_URL` | `https://data-api.binance.vision` | Endpoint công khai chỉ đọc của Binance cho kiểm thử lịch sử và đồng bộ giá Paper |
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | `""` | Khóa HMAC Binance Spot Testnet (`SecretStr`, tự ẩn trong log) |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | `""` / `o3-mini` | Khóa và model OpenAI tùy chọn cho AI đánh giá lệnh; tự chuyển về `ABSTAIN`/`HOLD` khi bỏ trống |
| `SECRET_KEY` | chuỗi mẫu dev | Khóa bí mật cốt lõi (bắt buộc đổi sang chuỗi ngẫu nhiên tối thiểu 32 ký tự khi `APP_DEMO_MODE=false` hoặc `ENVIRONMENT=production`) |
| `TRADER_API_KEY` / `RISK_MANAGER_API_KEY` | `""` / `""` | Khóa RBAC cấp máy chủ gán quyền `["TRADER"]` và `["TRADER", "RISK_MANAGER"]` |
| `WEBHOOK_URL` / `DISCORD_WEBHOOK_URL` | `""` / `""` | Đường dẫn webhook JSON hoặc Discord nhận cảnh báo (`SecretStr`, tự ẩn trong log) |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | `""` / `""` | Thông tin Telegram Bot API tùy chọn để gửi cảnh báo rủi ro và Kill Switch |
| `WEBHOOK_TIMEOUT_SECONDS` | `5.0` | Thời gian chờ tối đa (giây) cho yêu cầu gửi cảnh báo webhook |

## Kiểm thử và cổng chất lượng

GitHub Actions CI chạy hai job trên mọi lượt push và pull request: `quality-gate` (kiểm tra lockfile, Ruff, Mypy nghiêm ngặt, 252 unit test) và `integration-tests` (container PostgreSQL 15, chạy migration Alembic, bộ integration test PostgreSQL).

Chạy kiểm tra lockfile, lint, kiểu nghiêm ngặt và bộ kiểm thử đơn vị cục bộ (`252` bài test):

```bash
uv lock --check
uv run ruff check .
uv run mypy app
uv run pytest tests/unit -ra
```

Hoặc chạy gộp lint, typecheck và unit test qua `Makefile`:

```bash
make check
```

Để chạy bộ kiểm thử tích hợp với container PostgreSQL:

```bash
docker compose -f docker-compose.test.yml up -d postgres-test
uv run alembic upgrade head
uv run pytest tests/integration -ra -k "not binance_testnet"
```

## Cấu trúc dự án

```text
ez-quant/
├── .github/                 # Quy trình CI (quality-gate + integration-tests Postgres), mẫu issue/PR, Dependabot
├── alembic/                 # Migration cơ sở dữ liệu (PostgreSQL 15)
├── app/
│   ├── ai/                  # Client OpenAI responses.parse và dịch vụ AI đánh giá lệnh fail-closed
│   ├── api/                 # Xác thực RBAC cấp máy chủ và route FastAPI v1 (dashboard + admin)
│   ├── backtest/            # Bộ kiểm thử lịch sử tất định (nến synthetic & công khai chỉ đọc)
│   ├── config/              # Pydantic Settings cùng kiểm tra an toàn và SECRET_KEY lúc khởi động
│   ├── core/                # Tiện ích lõi dùng chung và chỉ số PrometheusMetrics
│   ├── db/                  # Engine SQLAlchemy bất đồng bộ và quản lý phiên
│   ├── demo/                # Bộ mô phỏng Paper tất định không cần cấu hình
│   ├── execution/           # Gateway, preflight, chống trùng, state machine, rate limiter, đối soát
│   ├── indicators/          # Bộ tính chỉ báo EMA, RSI, ATR bằng Decimal
│   ├── market_data/         # Client REST/WS Binance Testnet, nguồn giá công khai chỉ đọc, sửa thiếu nến
│   ├── models/              # Mô hình ORM SQLAlchemy
│   ├── notifications/       # Bộ gửi cảnh báo bất đồng bộ Telegram, Discord & Webhook JSON
│   ├── risk/                # RiskEngine, CircuitBreaker, KillSwitch và dịch vụ phê duyệt
│   ├── services/            # Tầng TradingControlBackend hợp nhất (Demo & PostgreSQL)
│   ├── strategy/            # BaseStrategy, StrategyRegistry tùy chỉnh và quy tắc tất định
│   ├── web/                 # Bảng điều khiển Web song ngữ HTML/CSS/JS và Phòng kiểm thử lịch sử
│   ├── main.py              # Điểm khởi chạy FastAPI (/metrics, /health, /docs, /dashboard, /favicon.ico)
│   └── worker.py            # Worker bất đồng bộ xử lý dữ liệu thị trường, AI review, rủi ro & đề xuất lệnh
├── docs/
│   ├── screenshots/         # Ảnh chụp màn hình desktop/mobile EN & VI và Backtest Lab đã xác minh
│   └── *.md                 # Tài liệu ADR (gồm ADR-006), chính sách rủi ro và ghi chú Phase 5A
├── scripts/                 # Script xác minh Phase 5A với PostgreSQL và Testnet
├── tests/                   # 252 bài unit test + bộ integration test PostgreSQL
├── Dockerfile
├── docker-compose.yml       # Stack sẵn sàng triển khai kèm dịch vụ migrate chạy một lần
├── docker-compose.override.yml # Thiết lập auto-reload và gắn thư mục cho môi trường dev
├── Makefile
├── main.py                  # Công cụ CLI (`main.py --demo` và `main.py backtest`)
└── pyproject.toml
```

## Bảo mật và cảnh báo rủi ro tài chính

> **Cảnh báo: Rủi ro tài chính và cơ chế khóa thực thi**
> Giao dịch tiền mã hóa tiềm ẩn rủi ro mất vốn rất cao. Phần mềm này được phát hành nguyên trạng theo Giấy phép MIT, không đi kèm bất kỳ bảo đảm lợi nhuận hay bảo hành nào.
>
> - Mặc định hệ thống chạy với `APP_DEMO_MODE=true`, `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED` và `HUMAN_APPROVAL_REQUIRED=true`. Không có lệnh tiền thật nào được gửi lên Binance.
> - Tuyệt đối không commit file `.env`, khóa API hay bí mật vào Git.
> - Không cấp quyền rút tiền (withdrawal), ký quỹ (margin) hoặc hợp đồng tương lai (futures) cho bất kỳ khóa API nào kết nối với phần mềm này.
> - Xem [`SECURITY.md`](SECURITY.md) để nắm rõ kiến trúc bảo mật, cơ chế phân quyền RBAC cấp máy chủ, quy tắc ẩn khóa bí mật và cách báo cáo lỗ hổng riêng tư.

## Đóng góp và giấy phép

Hoan nghênh mọi đóng góp cho dự án. Đọc [`CONTRIBUTING.md`](CONTRIBUTING.md) trước khi tạo pull request và xem [`CHANGELOG.md`](CHANGELOG.md) để theo dõi lịch sử phiên bản.

Phát hành theo [Giấy phép MIT](LICENSE).

## Hệ sinh thái EzManager

EzQuant là một phần của hệ sinh thái phần mềm **[EzManager](https://ezmanager.info.vn/)**:

| Sản phẩm | Lĩnh vực | Liên kết |
| --- | --- | --- |
| **EzManager Hub** | Tổng quan hệ sinh thái, danh mục sản phẩm và liên hệ | [ezmanager.info.vn](https://ezmanager.info.vn/) |
| **EzResort** | Nền tảng vận hành khách sạn và khu nghỉ dưỡng | [ezresort.info.vn](https://ezresort.info.vn/) |
| **EzPOS** | Phần mềm POS máy tính ngoại tuyến miễn phí cho bán lẻ và F&B | [KinSred/ezpos-app](https://github.com/KinSred/ezpos-app) |
| **EzArrivals** | Công cụ theo dõi chuyến bay đến sân bay Việt Nam độc lập | [arrivals.io.vn](https://arrivals.io.vn/) |
| **EzDistribution** | Vận hành phân phối sỉ B2B và quản lý kho (Hệ sinh thái EzManager) | Triển khai trực tiếp qua [EzManager](https://ezmanager.info.vn/) |
| **EzBook** | Quản lý đặt sân và vận hành địa điểm | [KinSred/ez-book](https://github.com/KinSred/ez-book) |
| **EzRecon** | Công cụ đối soát sao kê ngân hàng Việt Nam cục bộ | [KinSred/ez-recon](https://github.com/KinSred/ez-recon) ([Bản dùng thử](https://kinsred.github.io/ez-recon/)) |
| **EzQuant** | Hệ thống giao dịch thuật toán và kiểm soát rủi ro (kho mã này) | [KinSred/ez-quant](https://github.com/KinSred/ez-quant) |
