# Bot Giao Dịch Thuật Toán Binance

Một hệ thống bot giao dịch thuật toán nâng cao, tối ưu cho xử lý đồng thời và được kiểm duyệt chặt chẽ, xây dựng dành riêng cho thị trường Binance Spot.

**Trạng thái hiện tại**: Phase 5A - Đã vượt qua cổng kiểm duyệt chất lượng nội bộ (Local Quality Gate). Chờ xác minh hoạt động thực tế (Operational Verification Pending). Các tính năng giao dịch và đặt lệnh (matching-engine) thực tế trên sàn đang được khóa để đảm bảo an toàn.

## Tính năng nổi bật

- **Kiểm Duyệt Preflight Nghiêm Ngặt**: Xác minh kỹ lưỡng trạng thái bối cảnh (số dư tài khoản, phân bổ tài sản, các lệnh đang mở) trước khi gửi yêu cầu đến sàn giao dịch, đảm bảo an toàn tuyệt đối và tuân thủ các quy tắc rủi ro.
- **Chống Trùng Lặp Nguyên Tử (Atomic Deduplication)**: Sử dụng kỹ thuật `INSERT ... ON CONFLICT DO NOTHING` của PostgreSQL để đạt tính nguyên tử thực sự, ngăn chặn hoàn toàn việc đặt lệnh trùng lặp.
- **Máy Trạng Thái (State Machine) Mạnh Mẽ**: Đảm bảo dữ liệu bền vững ngay cả khi hệ thống gặp sự cố. Mô hình hai giao dịch (dual-transaction) bảo toàn trạng thái xoay quanh các lệnh gọi API bên ngoài, xử lý thông minh các trạng thái mạng `UNKNOWN` để có thể đối soát thủ công.
- **Giới Hạn Tần Suất (Rate Limiting) Đồng Thời**: Sử dụng `asyncio.Condition` làm rate limiter toàn cục nhằm xử lý các mốc giới hạn (cooldown 429) của Binance và tự động tạm ngưng khi bị cấm IP (lỗi 418).
- **Luồng Dữ Liệu WebSocket**: Tích hợp mượt mà theo thời gian thực với Binance Spot Testnet bằng phương thức đăng ký dựa trên chữ ký bảo mật HMAC-SHA256.
- **Tích Hợp AI Review**: Kiến trúc có thể cắm (pluggable) dành cho AI Reviewer để liên tục đánh giá chiến lược giao dịch trong tương lai.

## Kiến Trúc & Công Nghệ

- **Ngôn ngữ**: Python 3.12+
- **Cơ Sở Dữ Liệu**: PostgreSQL 15 (thông qua SQLAlchemy & Asyncpg) + Alembic để quản lý migration
- **Caching & Locking**: Redis
- **Testing**: Pytest kết hợp toàn diện với `pytest-asyncio`, `pytest-cov`, và `MagicMock` (Mục tiêu độ phủ mã > 95%).
- **Quản lý Package**: `uv`

## Cấu Trúc Dự Án

- `/app`: Các logic cốt lõi của ứng dụng (execution, market data, indicators, strategy, ai reviewer).
  - `/execution`: Gateway giao tiếp sàn, máy trạng thái, chống trùng lặp, bộ lọc, preflight, stream client.
- `/tests`: Bộ test toàn diện (Unit & Integration tests).
- `/scripts`: Các script shell hỗ trợ CI/CD và xác minh hoạt động (operational verification).
- `docker-compose.yml` / `docker-compose.test.yml`: Môi trường hạ tầng container cho Postgres và Redis.
- `Makefile`: Các lệnh rút gọn hỗ trợ chạy ứng dụng và test.

## Hướng Dẫn Cài Đặt

### Yêu Cầu Hệ Thống
- Docker & Docker Compose
- `uv` (Trình quản lý package Python siêu tốc)
- Python 3.12

### 1. Cấu Hình Biến Môi Trường
Copy file môi trường mẫu và thiết lập lại:
```bash
cp .env.example .env.local
```
*(Đối với Binance Testnet, hãy cấu hình file `.env.testnet.local` bằng thông tin HMAC credentials của bạn).*

### 2. Khởi Động Hạ Tầng
Chạy các cơ sở dữ liệu cần thiết (PostgreSQL và Redis):
```bash
docker compose up -d
```
Để chạy integration test, hãy khởi động môi trường test:
```bash
docker compose -f docker-compose.test.yml up -d postgres-test
```

### 3. Database Migrations
Chạy công cụ Alembic để nâng cấp schema cơ sở dữ liệu lên phiên bản mới nhất:
```bash
uv run alembic upgrade head
```

## Chạy Ứng Dụng

Để chạy worker giao dịch chính (hiện tại đang lắng nghe dữ liệu từ stream testnet):
```bash
uv run main.py
```

## Testing & Xác Minh

Hệ thống có quy định cực kỳ khắt khe về độ phủ mã (Branch coverage yêu cầu >90% toàn dự án, >95% đối với các module cốt lõi).

Chạy toàn bộ test suite:
```bash
uv run pytest -q -ra
```

Chạy test và xem độ phủ mã:
```bash
uv run pytest --cov=app --cov-branch --cov-report=term-missing
```

### Xác Minh Hoạt Động (Operational Verification)

Để xác minh hệ thống hoạt động thực tế với testnet và postgres nội bộ (yêu cầu của Phase 5A):
```bash
./scripts/verify_phase5a_postgres.sh
./scripts/verify_phase5a_testnet.sh
```

## Cảnh Báo An Toàn

- **CHỈ KIỂM THỬ (VALIDATION ONLY)**: Mặc định, hệ thống hoạt động trong chế độ `VALIDATION_ONLY`. Mọi hình thức giao dịch bằng tiền thật đang bị khóa.
- Tuyệt đối không commit các khóa Binance API (Key/Secret) vào repository. Hãy luôn sử dụng biến môi trường.
