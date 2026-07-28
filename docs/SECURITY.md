# Security Policy

Dự án này là một hệ thống giao dịch tự động kết nối với Binance và OpenAI. An toàn tài chính và bảo mật dữ liệu là ưu tiên tuyệt đối.

## 1. Trạng thái Live Trading
Hệ thống **MẶC ĐỊNH LUÔN KHÓA** giao dịch tiền thật (`LIVE_TRADING_ENABLED=false`).
Trong phiên bản hiện tại, hệ thống CHỈ hoạt động trên **Binance Spot Testnet**.

Việc mở khóa Live Trading trên production không thể thực hiện chỉ bằng một biến cờ (boolean flag) đơn lẻ, mà yêu cầu tối thiểu:
1. `LIVE_TRADING_ENABLED=true`
2. `ENVIRONMENT=production`
3. Token xác nhận lúc khởi động (Startup acknowledgement token)
4. Xác nhận kết nối API
5. Operator confirmation trên Dashboard.

## 2. API Keys & Secrets
- **Không bao giờ** commit tệp `.env` hay bất kỳ API key/secret nào vào repository.
- File `.env.example` chỉ chứa các giá trị placeholder.
- API Key sử dụng cho Testnet và Production phải khác nhau hoàn toàn.
- API Key **TUYỆT ĐỐI KHÔNG** được cấp quyền rút tiền (Withdrawal).
- API Secret, Signature, và Authorization headers phải được redact (ẩn) khỏi mọi log, stdout, hay database.

## 3. Quyền hạn của AI
AI Signal Reviewer (OpenAI) chỉ đóng vai trò đánh giá tín hiệu.
- AI **không có** API key của sàn.
- AI **không thể** gọi trực tiếp Order Executor.
- AI **không thể** quyết định Quantity cuối cùng hoặc thay đổi Risk limits.
- Bất kỳ lỗi cấu trúc JSON, Enum sai, hoặc timeout từ AI đều tự động fallback về trạng thái `HOLD`.

## 4. IP Whitelisting & Network
Khuyến nghị thiết lập IP Whitelist trên sàn giao dịch cho API key đang dùng (trỏ tới tĩnh IP của server production).
Chỉ mở port cho Dashboard HTTP qua Nginx (có SSL/TLS) và yêu cầu xác thực. Không expose trực tiếp Uvicorn/FastAPI ra Internet mà không qua Reserve Proxy bảo vệ (như Cloudflare, Nginx, ALB).

## 5. Dependencies
- Toàn bộ dependency được pin version chính xác trong `uv.lock`.
- Mọi bản cập nhật dependency phải vượt qua test (Unit, Integration, Type, Lint, Vulnerability scan).

## 6. Audit Logging
Tất cả các hành động nhạy cảm từ người dùng trên Dashboard đều được lưu Audit Log vào Database (có timestamp, user ID, hành động cụ thể):
- Phê duyệt / Từ chối (Approve / Reject) Proposal.
- Tạm dừng / Tiếp tục (Pause / Resume) Bot.
- Kích hoạt / Tắt Kill Switch.
- Đóng vị thế thủ công.
