# ADR 001: Async Worker instead of Celery

## Status
Accepted

## Context
Hệ thống cần thực thi các tác vụ nền (background tasks) dài hạn như duy trì WebSocket connection với Binance, tính toán indicator, sinh tín hiệu, và đối soát (reconciliation) định kỳ.
Theo truyền thống, `Celery` là một công cụ mạnh mẽ và phổ biến để quản lý các tác vụ nền trong hệ sinh thái Python. Tuy nhiên, `Celery` thích hợp hơn cho các tác vụ vụn (task-based), chạy rời rạc, và tốn nhiều overhead cấu hình/triển khai.
Với hệ thống giao dịch này, việc nhận sự kiện từ WebSocket và phản ứng tức thì với candle close là tối quan trọng, yêu cầu `asyncio` event loop và I/O networking mạnh mẽ, vốn không phải là thế mạnh chính của kiến trúc Celery worker mặc định (dù Celery hỗ trợ async thông qua pool).

## Decision
Sử dụng một tiến trình Python độc lập (Custom Async Worker Process) chạy `asyncio.TaskGroup` để quản lý các tác vụ nền, thay vì sử dụng `Celery` cho phiên bản đầu tiên.
- Các long-running tasks sẽ được tạo như các task trong `asyncio.TaskGroup`.
- Redis được sử dụng cho distributed lock (ngăn chặn worker chạy song song gây duplicate order) và caching.
- PostgreSQL lưu trữ trạng thái bền vững.

## Consequences
- **Positive:** Giảm độ phức tạp hạ tầng (không cần chạy Celery worker process, Celery beat, RabbitMQ/Redis queue routing phức tạp). Code base đơn giản, tận dụng tối đa `asyncio` và `websockets` thuần túy. Khả năng kiểm soát timing/monotonic loop rất chặt chẽ.
- **Negative:** Nếu khối lượng công việc mở rộng (phân tán nhiều máy chủ xử lý hàng ngàn symbol), việc điều phối (orchestration) giữa nhiều async worker sẽ khó khăn hơn so với một task queue trưởng thành như Celery.
- **Mitigation:** Thiết kế Worker Interface trừu tượng. Các domain service hoàn toàn không quan tâm đến cơ chế gọi. Nếu trong tương lai cần scale-out các tác vụ nặng, có thể dễ dàng đẩy chúng qua Celery task mà không sửa đổi logic service cốt lõi.
