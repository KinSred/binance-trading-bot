# ADR 002: Separate API and Worker Processes

## Status
Accepted

## Context
Hệ thống cần cung cấp các REST endpoint thông qua FastAPI cho việc tra cứu dữ liệu (Dashboard), gửi phê duyệt lệnh, và thực hiện thay đổi trạng thái (Pause/Resume/Kill Switch). Đồng thời, hệ thống cũng có một khối lượng lớn công việc nền (background jobs) như kết nối WebSocket để lấy market data, chạy Indicator, Strategy, AI Reviewer và định kỳ Reconciliation.
Nếu kết hợp cả API và Background Worker trong cùng một tiến trình (process) Uvicorn/FastAPI, việc tính toán hoặc các I/O task nặng có thể block event loop của API, dẫn đến việc API phản hồi chậm, hoặc worse case, không thể trigger Kill Switch kịp thời.

## Decision
Tách biệt hoàn toàn API và Worker thành 2 process độc lập, mặc dù chúng có thể chia sẻ chung codebase và Docker image.
- **API Process**: Chạy FastAPI bằng Uvicorn/Gunicorn. Chuyên xử lý các request HTTP (Dashboard, Webhooks, Approval).
- **Worker Process**: Chạy bằng lệnh `python -m app.worker`. Chuyên quản lý background event loop (WebSocket, Signal Generation, Reconciliation, Risk Monitoring).
- Cả hai giao tiếp với nhau qua **Database** (PostgreSQL) và **Redis** (Pub/Sub hoặc shared state).

## Consequences
- **Positive**: Đảm bảo High Availability cho API endpoints (Kill Switch luôn sẵn sàng). Tránh tình trạng event loop của Uvicorn bị block bởi logic sinh tín hiệu hoặc gửi request dài hạn tới OpenAI.
- **Negative**: Cần quản lý cấu hình deploy cẩn thận hơn, đảm bảo worker và API chạy chung phiên bản code. Yêu cầu thêm Redis để giao tiếp nhanh.
