[English](README.md) | [Tiếng Việt](README.vi.md)

# Binance Algorithmic Trading Bot

[![Phiên bản](https://img.shields.io/badge/phi%C3%AAn%20b%E1%BA%A3n-v1.0.0-1d4ed8)](CHANGELOG.md)
[![Giấy phép: MIT](https://img.shields.io/badge/gi%E1%BA%A5y%20ph%C3%A9p-MIT-047857)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688)](app/main.py)
[![CI](https://github.com/KinSred/binance-trading-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/KinSred/binance-trading-bot/actions/workflows/ci.yml)

Hệ thống giao dịch thuật toán, kiểm soát rủi ro và bảng điều khiển giám sát ưu tiên an toàn dành cho Binance Spot.

Dự án chạy ngay ở Chế Độ Mô Phỏng Paper không cần cấu hình (`APP_DEMO_MODE=true`), kết hợp bộ quy tắc chiến lược EMA/RSI/ATR tất định, giới hạn rủi ro số thập phân cứng, AI đánh giá lệnh theo cơ chế đóng an toàn (fail-closed), quy trình phê duyệt thủ công và bảng điều khiển web song ngữ (`EN | VI`) phục vụ trực tiếp từ FastAPI. Định tuyến đặt lệnh tiền thật mặc định luôn bị khóa (`LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED`).

![Bảng điều khiển giao diện tối tiếng Việt của Binance Algorithmic Trading Bot](docs/screenshots/dashboard-vi.png)

## Tính năng chính

- **Chế độ Mô Phỏng Paper không cần cấu hình**: Chạy ngay mà không cần cài PostgreSQL, Redis hay khóa API Binance. `app/demo/simulator.py` thực thi trực tiếp các thành phần lõi `IndicatorEngine`, `StrategyEngine`, `RiskEngine`, `CircuitBreaker`, `BinanceRateLimiter` và `ReconciliationService` trên dữ liệu nến mô phỏng của `BTCUSDT`, `ETHUSDT` và `SOLUSDT` ở các khung thời gian `15m`, `1h` và `4h`.
- **Chuỗi chỉ báo và chiến lược tất định**: Tính `EMA(20)`, `EMA(50)`, `RSI(14)` và `ATR(14)` trên nến đã đóng bằng kiểu `Decimal` của Python. Hệ thống đánh giá xu hướng, vùng động lượng vào lệnh (`RSI 50-68`) và tín hiệu thoát lệnh kèm lý do quy tắc rõ ràng.
- **Bộ máy rủi ro cứng và Kill Switch bền vững**: Áp dụng giới hạn `0.25%` rủi ro mỗi lệnh, khóa lỗ ngày `1.0%`, ngưỡng Kill Switch sụt giảm tổng `5.0%`, tỷ trọng vị thế tối đa `10.0%`, cắt lỗ `1.5x ATR`, tỷ lệ lợi nhuận/rủi ro mục tiêu `2.0:1` và chỉ giao dịch Spot `1x` chiều mua (long-only). Việc mở lại Kill Switch yêu cầu nhập chính xác chuỗi xác nhận `I CONFIRM RESET`.
- **AI đánh giá lệnh theo cơ chế fail-closed**: Đưa ra kết luận `CONFIRM`, `VETO` hoặc `ABSTAIN` theo ngưỡng tin cậy tối thiểu `0.65`. Bộ đánh giá AI không bao giờ nhận khóa API sàn, không thể ghi đè khối lượng của Risk Engine và tự động chuyển về `HOLD` khi quá thời gian chờ, sai cấu trúc dữ liệu hoặc độ tin cậy thấp.
- **Cổng an toàn có người vận hành phê duyệt**: Giữ mặc định `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED` và `HUMAN_APPROVAL_REQUIRED=true`. Hệ thống bắt buộc dùng endpoint Testnet, kiểm tra tĩnh AST chặn `POST/DELETE /api/v3/order` trong `app/execution/gateway.py`, chống trùng lệnh nguyên tử bằng PostgreSQL (`INSERT ... ON CONFLICT DO NOTHING`), lưu trạng thái hai giao dịch và ẩn khóa bí mật bằng `SecretStr`.
- **Bảng điều khiển Web song ngữ tích hợp sẵn**: Phục vụ trực tiếp tại `/` và `/dashboard` không cần bước build frontend. Hỗ trợ chuyển đổi `EN | VI` tức thì, giao diện Tối/Sáng, biểu đồ nến Canvas sắc nét kèm đường EMA20/EMA50 và mức Vào lệnh/SL/TP, dải chỉ báo RSI(14)/ATR(14) đồng bộ, hàng đợi phê duyệt lệnh, sổ vị thế và lệnh thực thi, đối soát sổ cái và nhật ký kiểm toán.

## Ảnh chụp màn hình

| Giao diện sáng (Tiếng Anh) | Giao diện tối (Tiếng Anh) |
| --- | --- |
| ![Giao diện sáng bảng điều khiển](docs/screenshots/dashboard-light-en.png) | ![Giao diện tối bảng điều khiển](docs/screenshots/dashboard-en.png) |

| AI đánh giá lệnh & hàng đợi phê duyệt | Giao diện di động (390px, Tiếng Việt) |
| --- | --- |
| ![Bảng AI đánh giá lệnh](docs/screenshots/ai-reviewer-en.png) | <img src="docs/screenshots/dashboard-mobile-vi.png" alt="Giao diện di động tiếng Việt" width="320" /> |

## Kiến trúc tổng quan

```mermaid
flowchart LR
    Market["Dữ liệu thị trường (Demo Simulator hoặc Binance Spot Testnet WS/REST)"] --> Ind["IndicatorEngine (EMA20, EMA50, RSI14, ATR14)"]
    Ind --> Strat["StrategyEngine (Quy tắc vào/thoát lệnh tất định)"]
    Strat --> AI["AI Trade Reviewer (Fail-Closed: CONFIRM / VETO / HOLD)"]
    AI --> Risk["RiskEngine & Kill Switch (Định cỡ Decimal & Khóa sụt giảm)"]
    Risk --> Queue["Hàng đợi phê duyệt (TRADER / RISK_MANAGER)"]
    Queue --> Exec["Chuỗi thực thi (Preflight, Chống trùng, State Machine, Rate Limiter)"]
    Exec --> Recon["Đối soát sổ cái & Nhật ký kiểm toán"]
    Recon --> API["Máy chủ FastAPI (/api/v1/dashboard, /api/v1/admin, /docs)"]
    API --> UI["Bảng điều khiển Web song ngữ (EN / VI)"]
```

## Khởi chạy nhanh (Chế độ Mô Phỏng Paper)

### Yêu cầu môi trường

- Python `3.12+`
- Trình quản lý gói [`uv`](https://docs.astral.sh/uv/)

### Cài đặt và chạy

```bash
git clone https://github.com/KinSred/binance-trading-bot.git
cd binance-trading-bot
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Bạn cũng có thể khởi chạy bằng công cụ CLI đi kèm:

```bash
uv run python main.py --demo
```

Biến `APP_DEMO_MODE=true` được bật sẵn mặc định. Sau khi Uvicorn khởi chạy, mở các đường dẫn sau trên máy cục bộ:

- Bảng điều khiển Web: `http://127.0.0.1:8000/` (hoặc `/dashboard`)
- Tài liệu OpenAPI Swagger UI: `http://127.0.0.1:8000/docs`
- Kiểm tra trạng thái JSON: `http://127.0.0.1:8000/health` (hoặc `/api/v1/health`)

Trên bảng điều khiển, nhấn **Tiến +1 nến** hoặc bật **Tự động chạy** để sinh thêm nến mô phỏng, chuyển đổi cặp tiền (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`) và khung thời gian (`15m`, `1h`, `4h`), duyệt hoặc từ chối đề xuất giao dịch, chạy đối soát và thử các nút tạm dừng cùng Kill Switch.

## Triển khai đầy đủ (Docker, PostgreSQL & Redis)

Dùng Docker Compose khi bạn muốn chạy đồng thời PostgreSQL 15, Redis 7, dịch vụ FastAPI và worker dữ liệu thị trường chạy nền:

```bash
cp .env.example .env
docker compose up --build -d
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
| `GET` | `/`, `/dashboard` | Phục vụ Bảng điều khiển Web song ngữ tích hợp sẵn |
| `GET` | `/docs`, `/redoc` | Tài liệu tương tác OpenAPI và ReDoc |
| `GET` | `/health`, `/api/v1/health` | Phiên bản dịch vụ, trạng thái khóa thực thi, tạm dừng và Kill Switch |
| `GET` | `/api/v1/dashboard/overview` | Tổng tài sản, lãi/lỗ, mức sụt giảm, giá cặp tiền và trạng thái bot |
| `GET` | `/api/v1/dashboard/candles` | Nến OHLCV đã đóng, chuỗi EMA20/EMA50/RSI14/ATR14 và tín hiệu hiện tại |
| `GET` | `/api/v1/dashboard/orders` | Vị thế mở/đã đóng, đề xuất chờ duyệt và lệnh thực thi |
| `GET` | `/api/v1/dashboard/reviews` | Kết luận của AI Trade Reviewer và cấu hình cơ chế fail-closed |
| `GET` | `/api/v1/dashboard/risk` | Chính sách rủi ro, thước đo sụt giảm, circuit breaker, cảnh báo và nhật ký kiểm toán |
| `POST` | `/api/v1/dashboard/controls/pause` | Tạm dừng đánh giá tín hiệu và xác thực lệnh mới |
| `POST` | `/api/v1/dashboard/controls/resume` | Tiếp tục luồng xử lý sau khi tạm dừng |
| `POST` | `/api/v1/dashboard/controls/kill-switch/activate` | Kích hoạt Kill Switch bền vững (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/controls/kill-switch/reset` | Đặt lại Kill Switch bằng chuỗi xác nhận `I CONFIRM RESET` (`RISK_MANAGER`) |
| `POST` | `/api/v1/dashboard/proposals/{id}/approve` | Phê duyệt đề xuất sau khi kiểm tra lại bằng Risk Engine |
| `POST` | `/api/v1/dashboard/proposals/{id}/reject` | Từ chối đề xuất và ghi lý do vào nhật ký kiểm toán |
| `POST` | `/api/v1/dashboard/simulate/tick` | Tiến nến mô phỏng thêm `1-10` nhịp (chỉ hoạt động khi `APP_DEMO_MODE=true`) |
| `POST` | `/api/v1/dashboard/simulate/reset` | Đặt lại trạng thái mô phỏng về mốc ban đầu (chỉ hoạt động khi `APP_DEMO_MODE=true`) |
| `POST` | `/api/v1/dashboard/reconcile` | Chạy đối soát số dư và sổ lệnh |

Các endpoint quản trị lưu trên PostgreSQL cũng được gắn dưới `/api/v1/admin/*` (`/risk/status`, `/risk/decisions`, `/proposals`, `/kill-switch/*`, `/bot/*`). Khi `APP_DEMO_MODE=false`, mọi endpoint thay đổi trạng thái đều bắt buộc xác thực `X-API-Key` theo thời gian hằng số cùng các header `X-Operator-Id` và `X-Operator-Roles` (`TRADER` hoặc `RISK_MANAGER`).

## Cấu hình và biến môi trường

Xem đầy đủ cấu trúc cấu hình tại [`.env.example`](.env.example) và [`app/config/settings.py`](app/config/settings.py).

| Biến môi trường | Mặc định | Mô tả |
| --- | --- | --- |
| `APP_DEMO_MODE` | `true` | Bật Chế độ Mô Phỏng Paper cục bộ, không cần DB hay khóa sàn |
| `APP_HOST` / `APP_PORT` | `127.0.0.1` / `8000` | Địa chỉ và cổng lắng nghe của Uvicorn |
| `DEMO_INITIAL_EQUITY` | `25000.0` | Số vốn paper ban đầu (USDT) cho phiên mô phỏng |
| `EXECUTION_MODE` | `DISABLED` | Cổng thực thi (`DISABLED` hoặc `VALIDATION_ONLY`; chặn chế độ giao dịch thật lúc khởi động) |
| `LIVE_TRADING_ENABLED` | `false` | Khóa cứng ở giá trị `false` theo cơ chế an toàn của bản `v1.0.0` |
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
| `BINANCE_API_KEY` / `BINANCE_API_SECRET` | `""` | Khóa HMAC Binance Spot Testnet (`SecretStr`, tự ẩn trong log) |
| `OPENAI_API_KEY` | `""` | Khóa OpenAI tùy chọn cho AI đánh giá lệnh; tự chuyển về `HOLD` khi bỏ trống |
| `SECRET_KEY` | chuỗi mẫu dev | Khóa bí mật xác thực API vận hành (đổi sang chuỗi ngẫu nhiên mạnh khi `APP_DEMO_MODE=false`) |

## Kiểm thử và cổng chất lượng

Chạy đầy đủ kiểm tra lint, kiểm tra kiểu nghiêm ngặt và bộ kiểm thử đơn vị (`232` bài test):

```bash
uv run ruff check .
uv run mypy app
uv run pytest tests/unit -ra
```

Hoặc chạy gộp cả ba bước qua `Makefile`:

```bash
make check
```

Để chạy bộ kiểm thử tích hợp với container PostgreSQL:

```bash
docker compose -f docker-compose.test.yml up -d postgres-test
uv run pytest tests/integration -ra
```

## Cấu trúc dự án

```text
binance-trading-bot/
├── alembic/                 # Migration cơ sở dữ liệu (PostgreSQL 15)
├── app/
│   ├── ai/                  # Client và dịch vụ AI đánh giá lệnh fail-closed
│   ├── api/                 # Xác thực vận hành và route FastAPI v1 (dashboard + admin)
│   ├── config/              # Pydantic Settings cùng kiểm tra an toàn khi khởi động
│   ├── core/                # Tiện ích lõi dùng chung
│   ├── db/                  # Engine SQLAlchemy bất đồng bộ và quản lý phiên
│   ├── demo/                # Bộ mô phỏng Paper tất định không cần cấu hình
│   ├── execution/           # Gateway, preflight, chống trùng, state machine, rate limiter, đối soát
│   ├── indicators/          # Bộ tính chỉ báo EMA, RSI, ATR bằng Decimal
│   ├── market_data/         # Client REST/WS Binance, kiểm định, backfill và sửa thiếu nến
│   ├── models/              # Mô hình ORM SQLAlchemy
│   ├── risk/                # RiskEngine, CircuitBreaker, KillSwitch và dịch vụ phê duyệt
│   ├── strategy/            # Bộ chiến lược vào/thoát lệnh tất định
│   ├── web/                 # Bảng điều khiển Web song ngữ HTML/CSS/JS tích hợp sẵn
│   ├── main.py              # Điểm khởi chạy ứng dụng FastAPI
│   └── worker.py            # Worker bất đồng bộ xử lý dữ liệu thị trường và chiến lược
├── docs/
│   ├── screenshots/         # Ảnh chụp màn hình desktop/mobile EN & VI đã xác minh
│   └── *.md                 # Tài liệu ADR, chính sách rủi ro và bảo mật
├── scripts/                 # Script xác minh Phase 5A với PostgreSQL và Testnet
├── tests/                   # 232 bài unit test + bộ integration test PostgreSQL
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── main.py                  # Công cụ chạy CLI (`uv run python main.py --demo`)
└── pyproject.toml
```

## Bảo mật và cảnh báo rủi ro tài chính

> **Cảnh báo: Rủi ro tài chính và cơ chế khóa thực thi**
> Giao dịch tiền mã hóa tiềm ẩn rủi ro mất vốn rất cao. Phần mềm này được phát hành nguyên trạng theo Giấy phép MIT, không đi kèm bất kỳ bảo đảm lợi nhuận hay bảo hành nào.
>
> - Mặc định hệ thống chạy với `APP_DEMO_MODE=true`, `LIVE_TRADING_ENABLED=false`, `EXECUTION_MODE=DISABLED` và `HUMAN_APPROVAL_REQUIRED=true`. Không có lệnh tiền thật nào được gửi lên Binance.
> - Tuyệt đối không commit file `.env`, khóa API hay bí mật vào Git.
> - Không cấp quyền rút tiền (withdrawal), ký quỹ (margin) hoặc hợp đồng tương lai (futures) cho bất kỳ khóa API nào kết nối với phần mềm này.
> - Xem [`SECURITY.md`](SECURITY.md) để nắm rõ kiến trúc bảo mật, quy tắc quản lý khóa bí mật và cách báo cáo lỗ hổng riêng tư.

## Đóng góp và giấy phép

Hoan nghênh mọi đóng góp cho dự án. Đọc [`CONTRIBUTING.md`](CONTRIBUTING.md) trước khi tạo pull request và xem [`CHANGELOG.md`](CHANGELOG.md) để theo dõi lịch sử phiên bản.

Phát hành theo [Giấy phép MIT](LICENSE).
