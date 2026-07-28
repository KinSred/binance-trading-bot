# ADR 005: Event-Driven Candle Processing

## Status
Accepted

## Context
Xác định thời điểm kết thúc một nến (candle) là rất quan trọng để đảm bảo tính toán Indicator chính xác (chỉ dùng dữ liệu của nến đã đóng, tránh look-ahead bias hoặc tín hiệu nhiễu từ nến đang chạy).
Thay vì sử dụng một timer/scheduler định kỳ (wall-clock, vd `APScheduler` chạy mỗi phút), vốn có rủi ro bị lệch múi giờ (clock skew) hoặc network delay.

## Decision
Áp dụng cơ chế **Event-driven** dựa trên dữ liệu thật từ Binance WebSocket:
- Kết nối tới endpoint K-Line WebSocket của Binance.
- Lắng nghe event và kiểm tra trường `is_final` (hoặc `x` theo API Binance) để xác nhận nến đã đóng.
- Sử dụng exchange timestamp để làm nguồn thời gian thật.
- Deduplicate (loại bỏ trùng lặp) tín hiệu bằng composite key: `symbol + timeframe + candle_close_time`.
- Nếu WebSocket đứt kết nối, sử dụng REST API backfill (khi reconnect) và chỉ lấy các nến đã qua thời gian đóng cửa.

## Consequences
- **Positive**: Đảm bảo 100% đồng bộ với dữ liệu giao dịch của sàn. Tránh các lỗi liên quan đến clock drift của local server. Indicator được tính trên một dataset nhất quán.
- **Negative**: Tăng một chút độ trễ do phải đợi event từ WebSocket truyền về, nhưng hoàn toàn chấp nhận được so với sự an toàn dữ liệu mang lại. Cần logic xử lý WebSocket reconnect và backfill phức tạp hơn (sẽ có Candle Validator đảm nhiệm).
