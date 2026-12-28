# P3 – iOS Screen Capture

Báo cáo nghiên cứu đầy đủ: `design/P3-ios-capture.md` (thư mục tài liệu ngoài repo).

Tóm tắt: trên iOS 27, dùng `SCContentSharingPicker` và `SCStream` (ScreenCaptureKit) để chụp màn hình ngay trong app chính, với background mode `screen-capture`. Sau đó:

- OCR bằng Vision
- dịch bằng Translation framework
- hiển thị phụ đề trong PiP qua `AVSampleBufferDisplayLayer`

App được build trên GitHub Actions (macOS), rồi ký và cài từ Windows bằng Sideloadly với Apple ID miễn phí.

Thư mục này sẽ chứa source Swift và cấu hình build khi bắt đầu bước A1.
