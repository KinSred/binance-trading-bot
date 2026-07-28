# Risk Policy

Tài liệu này xác định các quy tắc quản lý rủi ro cố định trong hệ thống, được thiết kế để bảo vệ vốn tối đa.
Các quy tắc này được thực thi cứng trong code của **Risk Engine**, không thể bị AI ghi đè (override) hay thay đổi thông qua prompt.

## 1. Cấu hình mặc định giới hạn rủi ro

```yaml
risk_per_trade_pct: 0.25      # Chấp nhận rủi ro tối đa 0.25% equity cho một lệnh
max_daily_loss_pct: 1.0       # Ngưng toàn bộ giao dịch trong ngày nếu lỗ > 1%
max_total_drawdown_pct: 5.0   # Bật Persistent Kill Switch nếu Equity giảm > 5% từ đỉnh
max_position_value_pct: 10.0  # Một vị thế không quá 10% tổng tài sản
max_open_positions: 1         # Chỉ mở tối đa 1 vị thế cùng lúc
minimum_reward_risk: 1.5      # RR tối thiểu (Take profit / Stop loss)
max_signal_age_seconds: 60    # Tín hiệu quá 60s sẽ bị từ chối
max_price_deviation_pct: 0.20 # Chênh lệch giá thị trường với entry price > 0.2% -> từ chối
max_spread_pct: 0.10          # Spread thị trường lớn > 0.1% -> từ chối
ai_minimum_confidence: 0.65   # Tín hiệu AI tự tin < 0.65 -> HOLD
allow_leverage: false         # Không giao dịch đòn bẩy
allow_short: false            # Không giao dịch Short
allow_martingale: false       # Không cho phép Martingale
allow_averaging_down: false   # Không cho phép DCA khi giá giảm
human_approval_required: true # Mặc định YÊU CẦU người dùng phê duyệt lệnh (PROPOSED -> APPROVED)
```

## 2. Kích hoạt Giới Hạn (Limits Activation)

### 2.1 Mức rủi ro theo ngày (Max Daily Loss)
Khi số tiền lỗ trong ngày theo chuẩn giờ UTC chạm ngưỡng `max_daily_loss_pct`:
- Reject toàn bộ tín hiệu tạo lệnh mới.
- **Không tự động đóng** vị thế đang mở nếu việc đóng có thể dẫn đến rủi ro trượt giá mạnh, thay vào đó để stop-loss hoặc chiến lược thoái lui tiêu chuẩn xử lý (Exit policy).
- Trạng thái khóa sẽ được reset tự động vào lúc 00:00 UTC của ngày hôm sau.
- Hệ thống gửi Alert (cấp độ Critical).

### 2.2 Drawdown tổng thể (Max Total Drawdown)
Khi Total Equity sụt giảm so với High-Water Mark vượt ngưỡng `max_total_drawdown_pct`:
- Bật **Persistent Kill Switch**.
- Reject mọi lệnh tạo mới.
- Hủy (Cancel) mọi order đang PENDING (nếu có thể thực hiện an toàn).
- Hệ thống rơi vào trạng thái Khóa Vĩnh Viễn (tính đến khi được can thiệp).
- Bắt buộc yêu cầu Admin/Operator **reset thủ công** thông qua giao diện Dashboard (kèm xác nhận 2 lớp / mật khẩu), có lưu vào Audit Log.

## 3. Position Sizing

Tất cả tính toán phải dùng kiểu `Decimal` trong Python.

- `risk_amount` = `equity` × (`risk_per_trade_pct` / 100)
- `stop_distance` = `abs(entry_price - stop_price)`
- `quantity_by_risk` = `risk_amount` / `stop_distance`
- `quantity_by_cap` = (`equity` × (`max_position_value_pct` / 100)) / `entry_price`
- `final_quantity` = `min(quantity_by_risk, quantity_by_cap)`

Sau đó `final_quantity` tiếp tục trải qua:
- Làm tròn số theo Step Size của Binance.
- Kiểm tra số lượng tối thiểu (Min Qty).
- Kiểm tra giá trị khối lượng tối thiểu (Min Notional).
- Kiểm tra số dư khả dụng (Balance).
- Kiểm tra Fee Buffer (chừa phí giao dịch).
- Nếu `final_quantity` làm tròn xong bằng 0 -> REJECT hoàn toàn lệnh.
