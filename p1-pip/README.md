# P1 – Dynamic PiP test

Một trang web gồm 4 chế độ thử, chọn bằng tham số `?mode=`:

| Mode | Kỹ thuật | Nội dung có động không |
|---|---|---|
| D | Phát video MP4 có sẵn (`media/static.mp4`), dùng làm mẫu đối chứng | Không |
| A | Vẽ chữ lên canvas, đưa vào video qua `canvas.captureStream()` | Có |
| B | Vẽ chữ lên canvas, mã hoá H.264 bằng WebCodecs, ghép thành fMP4 bằng `fmp4.js`, phát qua ManagedMediaSource | Có |
| C | Video nền (`media/bg.mp4`) chạy lặp, phụ đề là `VTTCue` thay đổi bằng JS | Phần phụ đề |

Trong mỗi khung hình, hoặc trong phụ đề với chế độ C, luôn có đồng hồ và số thứ tự câu. Nếu đồng hồ trong PiP đứng yên thì nghĩa là trang đã bị iOS dừng. Log được lưu vào `localStorage`, nên vẫn còn sau khi bạn quay lại từ game.

## Quy trình test trên iPhone (P1.1 → P1.3)

1. Mở URL trong Safari và chọn chế độ D.
2. Bấm **Chuẩn bị**, chờ video chạy, rồi bấm **Start PiP**.
3. Chuyển sang WuWa:
   - **P1.1:** PiP có còn nổi trên game không?
4. Bật **Tự đổi mỗi 3 s**, rồi lặp lại bước 1–3 với các chế độ A, B, C:
   - **P1.2:** phụ đề trong PiP có đổi khi đang ở trong WuWa không?
5. Chọn chế độ tốt nhất và để chạy 10 phút trong WuWa:
   - **P1.3:** đồng hồ có bị đứng không, PiP có tự tắt không?
6. Quay lại Safari, bấm **Copy log** và gửi log.

## Ghi chú kỹ thuật

- Trên máy tính, cả 4 chế độ đã được test bằng Chrome headless (Playwright): không lỗi JS, video phát được, `requestPictureInPicture` thành công.
- WebCodecs và ManagedMediaSource cần HTTPS, nên **phải test qua URL HTTPS**. Địa chỉ `http://192.168.x.x` trong mạng LAN sẽ không dùng được chế độ B.
- Muốn tạo lại video mẫu: `python tools/make_videos.py` (cần ffmpeg).
- Workflow `.github/workflows/pages.yml` deploy thư mục này lên GitHub Pages. Workflow chỉ chạy khi repo public, hoặc tài khoản có gói Pro/Student.
