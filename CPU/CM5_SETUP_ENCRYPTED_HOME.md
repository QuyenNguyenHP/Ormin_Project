# Cài đặt CPU Ormin CM5 và mã hóa 200 GB cho /home/drums

Quy trình áp dụng cho CPU Ormin gồm **CM5 Lite 4 GB RAM**, **Waveshare IPCBOX-CM5-A** và **microSD 256 GB**. Raspberry Pi OS khởi động từ microSD. Khi boot, ATSHA204 trên carrier hỗ trợ mở container LUKS2 và gắn ext4 tại `/home/drums`. `/boot/firmware`, phân vùng hệ điều hành và các thư mục người dùng khác nằm ngoài volume này. [Waveshare IPCBOX-CM5-A](https://docs.waveshare.com/IPCBOX-CM5-A) · [Kiến trúc DRUMS v1.1.1](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md)

## Kết quả trên CPU Ormin ngày 08/12/2026

CPU chạy Debian 13 arm64 từ microSD. Cấu hình đã dùng ATSHA204 có sẵn, tạo container `202G`, kiểm tra mở bằng keyslot recovery và xác minh hai bộ recovery trên hai USB riêng. USB 2 cũng có bản sao dữ liệu home trước khi chuyển. Sau một lần reboot không cắm USB, `/home/drums` tự mount từ `/dev/mapper/drums_home` và user `drums` đăng nhập SSH, đọc và ghi file thành công. Lần đo sau reboot cho **201.473.290.240 byte khả dụng**. Zram báo `backing_dev=none`.

Nghiệm thu tắt nguồn rồi bật lại còn chờ. Bản rollback chưa mã hóa `/home/drums.plaintext-backup.20261208T080659Z` vẫn còn tại thời điểm ghi nhận. Xử lý theo mục 6 sau khi nghiệm thu và được duyệt xóa.

## 1. Xác nhận phần cứng và dung lượng

- Kiểm tra SKU trên module hoặc bao bì. **4 GB là RAM**. Khe microSD/TF của box chỉ hoạt động với CM5 Lite, loại không có eMMC. Nếu module có eMMC, cần đổi sang CM5 Lite để dùng quy trình này hoặc thiết kế lại lưu trữ với NVMe của box. [Thông số khe TF và NVMe của Waveshare](https://docs.waveshare.com/IPCBOX-CM5-A#onboard-resources)
- Chuẩn bị nguồn DC phù hợp theo nhãn box, Ethernet, đầu đọc microSD, màn hình HDMI và bàn phím để bảo trì khi SSH hoặc encrypted home gặp lỗi.
- Chuẩn bị hai USB vật lý riêng, có phân vùng có thể xóa. USB 1 giữ bộ recovery. USB 2 giữ bản sao bộ recovery và bản sao lưu dữ liệu. Nếu USB 2 phải chứa gần 200 GB dữ liệu cộng bản cũ, tính dung lượng cho cả hai bản.
- Mục tiêu là **ít nhất 200.000.000.000 byte khả dụng** trên `/home/drums` trước khi cài HMI. Chọn container **`202G` = 202 GiB**. Thẻ 256 GB danh định tương đương khoảng 238,4 GiB trước phân vùng và định dạng. Container chiếm trước toàn bộ dung lượng trên root. LUKS2, metadata ext4 và block dự trữ làm giảm số byte user có thể ghi. Số nghiệm thu lấy từ `df -B1` trên CM5.

## 2. Kiểm tra OS hiện tại hoặc ghi microSD mới

Nếu máy đang chạy, bắt đầu bằng SSH với user `drums` và public key đã cấp. Chạy các lệnh kiểm tra dưới đây trước. Có thể giữ OS hiện tại nếu đạt yêu cầu. Khi cài mới, sao lưu nội dung cần giữ trước khi ghi thẻ.

1. Trên máy kỹ thuật, mở Raspberry Pi Imager, chọn Compute Module 5 và **Raspberry Pi OS 64-bit dựa trên Debian 13 Trixie**. Dùng Desktop cho HMI kiosk HDMI hoặc Lite cho máy chạy headless. Trong Imager đặt hostname, tạo user `drums`, cấu hình SSH bằng public key nếu dùng SSH và chọn đúng microSD 256 GB để ghi.
2. Khi box tắt nguồn, lắp module và microSD theo hướng dẫn Waveshare, rồi nối nguồn, HDMI và mạng. Để lần boot đầu hoàn tất mở rộng phân vùng. Giữ desktop autologin của `drums` tắt trong quá trình triển khai.
3. Với máy mới, cập nhật bằng `sudo apt update` và `sudo apt full-upgrade`, rồi reboot. Trên máy đang chạy, kiểm tra hiện trạng trước khi lên lịch cập nhật hoặc reboot.

Chạy các kiểm tra sau trên CM5.

```bash
cat /etc/os-release
uname -m
getconf LONG_BIT
getent passwd drums
timedatectl status
findmnt --mountpoint /
lsblk -p -o NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS,MODEL
df -hT / /var/lib
df -B1 --output=avail /var/lib
systemctl --failed
```

Yêu cầu `VERSION_ID=13`, `VERSION_CODENAME=trixie`, `aarch64`, 64 bit, giờ đã đồng bộ và user `drums` có home `/home/drums`. Xác nhận root chạy trên đúng microSD và đường dẫn `/var/lib` còn hơn **216.895.848.448 byte** để chứa file 202 GiB cộng chỗ cho OS, cập nhật và log. Kiểm tra mount hiện tại bằng `findmnt --mountpoint /home/drums` và kiểm tra xem `/var/lib/drums-secure.img` đã tồn tại hay chưa trước khi xử lý như cài mới. Hai USB recovery chỉ cần khi tạo và kiểm tra bộ khôi phục. [Raspberry Pi Imager](https://www.raspberrypi.com/documentation/computers/imager.html) · [Waveshare IPCBOX-CM5-A](https://docs.waveshare.com/IPCBOX-CM5-A)

## 3. Tạo đường bảo trì và cài công cụ ATSHA

Chọn đường bảo trì trước khi chuyển home. Với quy trình chuẩn của repo, tạo `drums-maint` nếu tài khoản này chưa tồn tại. Đăng nhập qua một phiên local hoặc SSH riêng, chạy `sudo -v` và xác nhận home là `/var/lib/drums-maint`. Nếu dùng SSH, cài public key cho tài khoản này và kiểm tra chính sách `AllowUsers` nếu có.

```bash
sudo useradd --user-group --create-home \
  --home-dir /var/lib/drums-maint --shell /bin/bash drums-maint
sudo passwd drums-maint
sudo usermod -aG sudo drums-maint
```

**Nếu vận hành bằng user `drums` như CPU Ormin đã triển khai**, dùng chính public key SSH đang được cấp, lưu thêm bản do root quản lý ngoài home, ví dụ tại `/etc/ssh/drums-home-keys/drums`. Thêm đường dẫn đó vào `AuthorizedKeysFile` của cấu hình SSH, giữ các đường dẫn đang dùng. Kiểm tra với `sudo sshd -t` và `sudo sshd -T -C user=drums,host=HOSTNAME,addr=CLIENT_IP` trước khi reload SSH. Mở một phiên SSH mới với `ssh -v` để xác nhận server báo đã dùng key từ đường dẫn ngoài home. Khi chuyển, chạy tác vụ root độc lập bằng systemd để tác vụ tiếp tục sau khi đóng tất cả phiên `drums`. Đường SSH dự phòng cho phép đăng nhập khi home chưa mount, còn sudo vẫn theo chính sách trên máy.

Trên Raspberry Pi OS có `raspi-config`, dùng `sudo raspi-config nonint do_i2c 0` rồi kiểm tra `/dev/i2c-1` và `dtparam=i2c_arm=on` trong `/boot/firmware/config.txt`. Nếu thiết bị I²C chưa xuất hiện, reboot rồi kiểm tra lại. ATSHA204 dùng I²C bus 1, địa chỉ `0x64`. Địa chỉ `0x50` là EEPROM và ATSHA có thể vắng trong kết quả scan khi đang ngủ. [Waveshare ATSHA204](https://docs.waveshare.com/IPCBOX-CM5-A#encryption-chip-atsha204) · [Bật I²C theo DRUMS](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#72-enable-i%C2%B2c)

Từ phiên bảo trì, tải bản phát hành đã chốt và kiểm tra commit trước khi chạy hai installer. Dùng đường dẫn cài mới `/opt/drums-security-src`.

```bash
sudo apt install git
sudo git clone --branch v1.1.1 --single-branch \
  https://github.com/azkikr316/CM5_encryption_ATSHA204A.git /opt/drums-security-src
cd /opt/drums-security-src
sudo git rev-parse HEAD
cat VERSION.txt
```

Nếu GitHub yêu cầu xác thực trên CM5, dùng máy kỹ thuật đã có quyền để tạo Git bundle của tag `v1.1.1`, truyền qua SSH và đối chiếu SHA-256 ở hai đầu trước khi clone từ bundle. Đối chiếu HEAD với `8f9ff814c29ffdcb0c62692e549a430cf64f6338` và version với `1.1.1`. Nếu khớp, cài CryptoAuthLib và công cụ DRUMS rồi đọc trạng thái chip.

```bash
sudo bash ./scripts/install-cryptoauthlib.sh
sudo bash ./scripts/install-project.sh
sudo /usr/local/sbin/drums-atsha --bus 1 --address 0x64 info
```

Ghi nhận serial CM5, serial ATSHA, policy slot 0 và hai trạng thái khóa. Nếu cần khóa chip mới, tắt máy đúng cách, chụp và kiểm tra bản sao hệ thống microSD bằng đầu đọc trên máy kỹ thuật trước khi thực hiện. Cất ảnh chứa dữ liệu hoặc khóa ở nơi đã mã hóa. [Cài công cụ và kiểm tra ATSHA](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#8-phase-2--install-cryptoauthlib-and-drums-tools)

## 4. Ghép chip và tạo volume LUKS2

### 4.1 Chọn theo trạng thái chip

- **Cả hai vùng chưa khóa.** Trên thiết bị thử, làm tuần tự README mục **9.2–10** để đặt policy slot 0, khóa cấu hình, cá thể hóa Data/OTP, tạo `unlock.conf` và kiểm tra kết quả dẫn xuất lặp lại. **Khóa ATSHA là vĩnh viễn.** Đối chiếu serial trước mỗi bước khóa. [Provisioning và ghép phần cứng](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#9-phase-3--inspect-and-personalize-the-atsha204)
- **Đã khóa cả hai vùng và có volume cũ.** Dùng đúng `unlock.conf` hoặc bộ recovery của volume đó. Giữ nguyên application ID và thông tin phần cứng đã ghép.
- **Đã khóa cả hai vùng và được xác nhận tạo volume mới.** Trên CPU Ormin, slot 0 là `8f80`, file `unlock.conf` đang là mẫu, và chưa có image DRUMS. Sau khi xác minh các điều kiện này, thử cấu hình mới tại thư mục tạm chỉ root truy cập, chạy `drums-atsha derive-key --config <FILE>` hai lần qua pipe đến công cụ hash và xác nhận lặp lại mà không in khóa. Sau đó lưu cấu hình đã kiểm tra hoặc tạo cấu hình chính thức bằng `generate-unlock-config.sh` rồi kiểm tra lại. Phép thử xác nhận chip tương thích với công cụ. Nguồn gốc và cách quản lý secret của chip cũ vẫn cần hồ sơ riêng. Dừng nếu một vùng khóa chưa hoàn tất, policy khác, hoặc kiểm tra dẫn xuất thất bại.

Lưu đúng `unlock.conf` của volume trong bộ recovery. Giữ khóa thô, recovery key và mật khẩu USB ngoài terminal log, chat và Git.

### 4.2 Chuẩn bị hai USB recovery

Nhận diện **từng USB vật lý** theo serial, dung lượng và đường dẫn `/dev/disk/by-id/usb-…-partN`. Nếu có filesystem cũ, kiểm tra ở chế độ chỉ đọc và tháo mount trước khi được duyệt xóa phân vùng đó. Chip đã khóa hay thẻ được cài mới không quyết định USB nào được xóa. [Nhận diện và chuẩn bị USB](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#112-identify-and-record-each-usb)

Chạy helper tại terminal của người vận hành. Khi thực hiện qua SSH, dùng `ssh -tt` để có terminal tương tác. Đặt `USB1_PARTITION` và `USB2_PARTITION` bằng hai đường dẫn by-id đã xác minh. Chạy riêng từng lệnh sau khi được duyệt xóa đúng phân vùng.

```bash
# USB 1
sudo env LC_ALL=C /usr/local/sbin/prepare-recovery-usb.sh \
  --device "${USB1_PARTITION:?Cần đường dẫn by-id của USB 1}" \
  --mapper drums_recovery_media --mountpoint /mnt/drums-recovery \
  --confirm ERASE-RECOVERY-PARTITION

# USB 2
sudo env LC_ALL=C /usr/local/sbin/prepare-recovery-usb.sh \
  --device "${USB2_PARTITION:?Cần đường dẫn by-id của USB 2}" \
  --mapper drums_recovery_media2 --mountpoint /mnt/drums-recovery2 \
  --confirm ERASE-RECOVERY-PARTITION
```

- Gõ **`YES`** tại terminal, đặt mật khẩu riêng cho USB, nhập lại để xác nhận, rồi nhập lần nữa để mở mapper. Terminal ẩn ký tự mật khẩu. Chờ dòng `Encrypted recovery USB is mounted at ...`. Kiểm tra mapper bằng `cryptsetup status`, mount ext4 bằng `findmnt --mountpoint` và marker `.drums-recovery-media`.
- Nếu `mkfs.ext4` dừng lâu ở `Creating journal` nhưng USB vẫn ghi và kernel không báo lỗi I/O, giữ nguyên USB và chờ. USB Kingston 128 GB trong lần triển khai này mất vài phút ở bước đó.
- Nếu `cryptsetup` báo chữ ký mơ hồ, kiểm tra phân vùng đã chọn bằng `sudo wipefs --no-act --output TYPE,OFFSET,UUID,LABEL "$USB1_PARTITION"` hoặc thay bằng biến USB 2. USB 1 trong lần triển khai này có cả dấu LUKS2 cũ và exFAT. Chỉ xóa chữ ký cũ sau khi thiết bị đã được xác minh và được duyệt dùng lại từ đầu. Với USB chứa recovery cần giữ, bảo toàn dữ liệu và chẩn đoán trước khi sửa.

### 4.3 Tạo volume và kiểm tra khôi phục

Giữ USB 1 mở và chạy biến thể dưới đây của README mục **11.6** với dung lượng `202G`.

```bash
RECOVERY_MOUNT1=/mnt/drums-recovery
RECOVERY_MAPPER1=drums_recovery_media
sudo findmnt --mountpoint "${RECOVERY_MOUNT1}" -o SOURCE,FSTYPE,OPTIONS,TARGET
sudo /usr/local/sbin/create-luks-container.sh \
  --container /var/lib/drums-secure.img \
  --size 202G \
  --owner drums:drums \
  --recovery-dir "${RECOVERY_MOUNT1}" \
  --recovery-mapper "${RECOVERY_MAPPER1}"
sudo stat -c '%s %n' /var/lib/drums-secure.img
sudo cryptsetup luksDump /var/lib/drums-secure.img
```

Xác nhận file có **216.895.848.448 byte**, LUKS version **2** và hai keyslot **0, 1**. Theo mục **11.7–11.12**, mở thử slot 1, mount chỉ đọc, kiểm tra marker và đo dung lượng khả dụng. Lập `SHA256SUMS` cho header, recovery key và cấu hình `unlock.conf`. Sao bộ này sang USB 2, xác minh checksum ở cả hai và dùng `cmp` để kiểm tra bản sao. Sao lưu `/home/drums` vào USB 2 và dùng `rsync` dry run với checksum và `--itemize-changes`. Danh sách khác biệt phải rỗng. Tháo mount, đóng cả hai mapper, rút USB và cất riêng trước khi chuyển home. [Kiểm tra slot recovery và sao lưu](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#117-fully-test-recovery-keyslot-1)

## 5. Chuyển /home/drums và nghiệm thu

1. Theo README mục **12.2–12.3**, mở volume tại mount tạm và chạy copy `initial`. Khi tới giờ chuyển, làm việc từ phiên `drums-maint` hoặc tác vụ root độc lập đã chuẩn bị ở mục 3. Dừng mọi dịch vụ ghi vào home, dừng autologin GUI và console nếu có, rồi đóng các phiên `drums`. Xác minh không còn tiến trình hoặc file mở liên quan trước khi chạy helper ở chế độ `final` và `verify`. Cả hai phải thành công. Kiểm tra marker `.drums-volume` và `lost+found`.
2. Theo mục **12.4–12.6**, giữ thư mục rollback có timestamp, thử runtime mapper, kiểm tra bản sao so với rollback và bật `drums-secure-home.service`. Nếu mount hoặc đối chiếu thất bại, giữ bản rollback và khôi phục đường dẫn home từ phiên bảo trì hoặc tác vụ root. Xác minh mapper và mountpoint đã đóng trước khi đưa thư mục cũ trở lại.
3. Với máy autologin bằng `drums`, cấu hình `Requires=drums-secure-home.service` và `After=drums-secure-home.service` cho các unit autologin đang dùng. Trên CPU Ormin, cả `lightdm.service` và `getty@tty1.service` đều có autologin. Kiểm tra dependency thực tế bằng `systemctl show`, rồi khởi động lại các unit sau khi home đã mount.
4. Thử reboot trước và theo dõi máy tự mount khi không cắm USB. Sau đó nghiệm thu hai lần boot từ trạng thái tắt hoàn toàn. Mỗi lần, đăng nhập theo đường SSH đã xác minh, chạy các lệnh dưới đây rồi thử tạo, đọc và xóa một file trong home bằng user `drums`. [Chuyển dữ liệu và kiểm tra boot](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#12-phase-6--migrate-homedrums)

```bash
systemctl is-enabled drums-secure-home.service
systemctl is-active drums-secure-home.service
findmnt --mountpoint /home/drums -o SOURCE,FSTYPE,OPTIONS,TARGET
lsblk -p -o NAME,TYPE,FSTYPE,MOUNTPOINTS
sudo cryptsetup status drums_home
sudo cryptsetup isLuks --type luks2 /var/lib/drums-secure.img
sudo stat -c '%U:%G %a %s' /home/drums/.drums-volume
df -B1 --output=source,avail,target /home/drums
df -hT /
```

Kết quả đạt khi service `enabled` và `active`, `cryptsetup status` báo `type: LUKS2`, nguồn mount là `/dev/mapper/drums_home`, marker là `root:root 444 0`, và cột `Avail` đạt ít nhất 200.000.000.000 byte trước khi nạp HMI hoặc dữ liệu lớn. Ghi lại kết quả và dung lượng trống của root. [Mẫu hồ sơ nghiệm thu từng máy](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/docs/deployment-record-template.md)

### Cách đọc kết quả mã hóa

```text
NAME                     TYPE  FSTYPE      MOUNTPOINTS
/dev/loop0               loop  crypto_LUKS
└─/dev/mapper/drums_home crypt ext4        /home/drums
```

Tên thiết bị loop có thể thay đổi. `crypto_LUKS` là lớp mã hóa trên microSD. Mapper `crypt` cung cấp ext4 đã mở khóa. Vì `df` báo dung lượng của filesystem đang mount, hãy dùng `lsblk` và `cryptsetup status drums_home` để kiểm chứng lớp mã hóa. Root có thể báo khoảng **93%** ngay khi `/home/drums` chỉ dùng khoảng **1%**, do root đã cấp trước chỗ cho file container 202 GiB.

File đã chuyển thành công và file mới ghi thực sự vào mount `/home/drums` được mã hóa tự động khi lưu xuống microSD. Ứng dụng và người dùng có quyền vẫn đọc, ghi bình thường khi volume đang mở. Khi tắt máy, dữ liệu trong container cần khóa để đọc. Các đường dẫn thực tế nằm ở filesystem khác, chẳng hạn đích của symlink trỏ ra ngoài home, thuộc phạm vi bảo vệ của filesystem đó. Hai USB lưu bản sao ở thời điểm sao lưu. Cần sao lưu lại để có các thay đổi phát sinh sau đó.

## 6. Bàn giao cho HMI Ormin

- Cài phần mềm và dữ liệu Ormin sau khi xác nhận mount. Đặt mã triển khai, SQLite/CSV và cấu hình nhạy cảm dưới `/home/drums` nếu cần chúng được mã hóa khi tắt máy. Đối chiếu đường dẫn thực tế với cấu hình backend. Kiểm tra swap trên thẻ, kể cả zram có disk writeback. Trên CPU Ormin đã đặt `[Main]` và `Mechanism=zram` trong drop-in `/etc/rpi/swap.conf.d/90-drums-ram-only.conf` rồi reboot. Xác nhận `cat /sys/block/zram0/backing_dev` trả về `none` và kiểm tra danh sách swap để phát hiện phân vùng hoặc file swap khác. [Hướng dẫn HMI trong dự án](../Firmware/docs/DEPLOY_RASPBERRY_PI.md) · [Raspberry Pi rpi-swap](https://github.com/raspberrypi/rpi-swap)
- Với triển khai HMI chính thức, ký manifest sau khi hoàn tất cài đặt. Loại trừ đúng những đường dẫn runtime cần ghi như database, CSV, cache và log, giữ các file phát hành tĩnh trong manifest. Dùng `configure-application-units.sh --unit ormin-hmi-backend.service` sau khi unit tồn tại, rồi bật và thử dependency theo README mục 13–15. Áp dụng thứ tự khởi động tương ứng cho Apache nếu đọc file từ encrypted home, và xác nhận kiosk chỉ chạy sau khi home đã mount trước khi bật autologin. [Manifest và dependency systemd](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#13-phase-7--create-signed-integrity-metadata)
- Nghiệm thu HMI và kiểm tra tình huống lỗi unlock trên thiết bị thử. Cập nhật bản sao dữ liệu vào USB 2 và kiểm tra khôi phục trước khi duyệt xóa đúng thư mục rollback. Trong thời gian giữ rollback, dữ liệu cũ trong thư mục đó vẫn đọc được trên phân vùng gốc theo quyền Linux. Xóa file trên microSD chỉ loại bản sao logic, vì flash có wear leveling. Ghi nhận cả các ảnh backup cũ còn plaintext và xử lý theo quy trình lưu giữ dữ liệu của dự án. [Thử lỗi và xử lý rollback](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#15-reboot-and-negative-tests)

Nếu mở khóa tự động lỗi, dùng `drums-maint` hoặc đường SSH của `drums` có public key ngoài home. Xem `sudo journalctl -b -u drums-secure-home.service --no-pager` và xác minh serial, mount, mapper. Dùng keyslot 1 từ USB đã xác thực để mở volume tại mountpoint bảo trì, ưu tiên chỉ đọc khi lấy dữ liệu. Nếu cả microSD hỏng, khôi phục từ bản sao lưu dữ liệu. Bộ recovery chứa header và khóa để mở container còn tồn tại. [Quy trình khôi phục mục 18](https://github.com/azkikr316/CM5_encryption_ATSHA204A/blob/v1.1.1/README.md#18-recovery-procedures)
