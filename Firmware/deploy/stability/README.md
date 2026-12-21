# Theo dõi độ ổn định firmware ORMIN

Trên thiết bị, `ormin-stability.timer` ghi một mẫu mỗi 5 phút vào
`/home/drums/.local/share/ormin-hmi/stability/firmware.jsonl`.
File nằm trên phân vùng home mã hóa. Mỗi dòng là một đối tượng JSON.
Timer hoạt động độc lập với backend, tiếp tục sau khi khởi động lại
và ghi nối tiếp cho đến khi tắt. Trong 24 giờ đủ dữ liệu có 288 mẫu định kỳ.

## Lấy dữ liệu sau 4–5 ngày

Từ máy phát triển, tại thư mục gốc dự án, chạy lệnh sau để xuất một mảng JSON
dùng cho dashboard. Script chỉ đọc các dòng đã ghi hoàn chỉnh.

```bash
ssh -p 36096 drums@proxy131.r3proxy.com \
  'python3 ~/Ormin_Project/Firmware/backend/data_collector/stability.py --export ~/.local/share/ormin-hmi/stability/firmware.jsonl' \
  > ormin-stability.json
```

Để giữ nguyên định dạng JSON Lines, dùng lệnh sau.

```bash
scp -P 36096 drums@proxy131.r3proxy.com:.local/share/ormin-hmi/stability/firmware.jsonl .
```

## Đọc các chỉ số

| Trường | Cách dùng |
| --- | --- |
| `time_utc`, `interval_s`, `boot_id`, `uptime_s` | Đổi UTC sang Asia/Singapore khi hiển thị. Dùng khoảng cách thực giữa hai mẫu để phát hiện khoảng trống. Đổi boot ID cho biết máy đã khởi động lại. |
| `cpu` | Nhiệt độ °C, xung kHz và cờ nguồn, giới hạn nhiệt, giảm xung tại lúc đo. Cờ có đuôi `_since_boot` ghi nhận sự kiện từ lúc khởi động. `busy_pct` và `iowait_pct` tính từ chênh lệch bộ đếm CPU, lần đầu lấy mẫu 0,25 giây. |
| `memory` | RAM khả dụng, tỷ lệ RAM đã dùng và swap. Các giá trị dung lượng dùng byte. |
| `firmware`, `hmi` | Trạng thái backend, số lần systemd tự khởi động lại, PID, RAM RSS và số luồng từng tiến trình. Tiến trình vắng mặt có giá trị null. HTTP và độ trễ tính bằng ms khi gọi API nội bộ qua Apache. |
| `collector` | `snapshots` là số lần commit SQLite thành công. `inserted_rows` đếm dòng mới, `updated_rows` đếm dòng có thay đổi. `csv_files` và `csv_bytes` đếm CSV đã ghi. `storage_failures` đếm lỗi ghi. |
| `collector.total.outages` | Mỗi chuỗi lỗi đọc Modbus liên tiếp tính một đợt, kể cả khi lần đọc đầu tiên đã lỗi. `read_failures` đếm mọi lần đọc lỗi, `recoveries` đếm lần đọc lại thành công. `offline_seconds` ước tính từ lúc phát hiện lỗi đầu tiên tới lần đọc thành công tiếp theo, gồm cả thời gian chờ và thời gian dừng giữa hai sự kiện. |
| `sender` | `sent_files`, `sent_bytes`, `sent_csv_files` đếm gói ASC, byte và số CSV trong gói khi SCP trả về thành công. Xử lý ở ứng dụng server nằm ngoài phép đo này. `archived` đếm gói đã lưu. `scp_failures` là một phần của `delivery_failures`. |
| `queue` | CSV chờ nén, số lô chờ xử lý, tuổi của mục cũ nhất theo thời gian sửa đổi. Mỗi lô có thể chứa CSV của kỳ trước. |
| `storage` | `database_bytes` và `database_delta_bytes` đo kích thước file SQLite và thay đổi từ mẫu trước. SQLite có thể tái sử dụng trang đã cấp phát. `locations` ánh xạ đường dẫn sang mã thiết bị trong `volumes`. `luks` kiểm tra UUID của thiết bị chứa file, null khi không xác định được. |
| `network` | Trạng thái eth0, eth1, wlan0, tín hiệu Wi-Fi nếu có, byte vào/ra, lỗi, gói bỏ, số lần mất tín hiệu vật lý. Lưu lượng giao diện gồm mọi ứng dụng. |
| `settings`, `errors` | Chu kỳ thu thập, gửi và nén. Mỗi mục trong `errors` chỉ ra một phép đo bị lỗi. |

Với `collector` và `sender`, cộng các trường `interval` trong khoảng báo cáo
hoặc lấy hiệu hai mốc `total`. Giá trị null là thiếu mốc đối chiếu hoặc bộ đếm
đã đặt lại. Hai file trạng thái nội bộ `collector.json` và `sender.json` giúp
giữ số đếm qua các lần khởi động. Chỉ cần lấy file báo cáo để dựng dashboard.

## Cài lại trên thiết bị ORMIN

Chạy từ `~/Ormin_Project/Firmware` trên thiết bị có service `drums-secure-home`
và `ormin-hmi-backend`. Khởi động lại backend sẽ áp dụng cài đặt tự chạy
của collector và bộ gửi.

```bash
sudo install -d /etc/systemd/system/ormin-hmi-backend.service.d
sudo install -m 0644 deploy/stability/stability.conf /etc/systemd/system/ormin-hmi-backend.service.d/
sudo install -m 0644 deploy/stability/ormin-stability.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl restart ormin-hmi-backend
sudo systemctl enable --now ormin-stability.timer
sudo systemctl start ormin-stability.service
systemctl list-timers ormin-stability.timer
```
