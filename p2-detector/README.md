# P2 – Subtitle Detector

Đọc video gameplay, phát hiện từng câu thoại mới và ghi ra file JSON Lines:

```json
{"timestamp": 7.6, "character": "Film Projectionist", "original_text": "I'll be honest with you, sir. ...", "event_type": "subtitle_changed", "confidence": 95.2}
{"timestamp": 30.6, "character": "Elderly Veteran", "original_text": "", "event_type": "subtitle_cleared"}
```

## Cách hoạt động

1. Lấy mẫu 5 khung hình mỗi giây, cắt hai vùng (ROI) theo tỉ lệ màn hình:
   - vùng **tên**: chữ vàng
   - vùng **thoại**: chữ trắng

   Có thể chỉnh vùng bằng `--roi file.json`.
2. Tách nét chữ bằng màu (HSV), bỏ các vùng sáng lớn của cảnh nền. Hộp thoại được coi là đang hiện khi có cả tên vàng và chữ trắng.
3. Dùng state machine để xử lý hiệu ứng chữ hiện dần:
   - **CHANGING** khi mask chữ còn thay đổi.
   - **STABLE** khi mask đứng yên 2 mẫu liên tiếp. Chỉ OCR (Tesseract) ở trạng thái này.
   - Timestamp lấy theo lúc chữ bắt đầu thay đổi.
4. Loại trùng: nếu câu mới giống câu cũ ≥ 85% (fuzzy), hoặc là phần nối dài của câu cũ, thì chỉ cập nhật câu cũ, không tạo sự kiện mới.
   - Nếu OCR ra rỗng hoặc độ tin cậy thấp, câu bị bỏ qua và OCR lại ở mẫu sau.
   - Câu chỉ có "..." được nhận bằng hình dạng.
5. Tên nhân vật được đọc nhiều lần trong mỗi câu. Các cách đọc giống nhau được gom nhóm, cuối cùng lấy cách đọc xuất hiện nhiều nhất.

## Lệnh

```powershell
..\.venv\Scripts\python detector.py "..\..\exempla video\kaiwa.mp4"           # -> out\kaiwa.events.jsonl
..\.venv\Scripts\python evaluate.py out\kaiwa.events.jsonl ground_truth\kaiwa.gt.jsonl --md out\kaiwa.report.md
..\.venv\Scripts\python -m unittest test_detector -v                          # 8 test với dữ liệu tổng hợp
```

Nếu Tesseract không nằm trong PATH, đặt biến `TESSERACT` trỏ tới `tesseract.exe`. Video gốc nằm ngoài repo, còn `data/` và `out/` đã được đưa vào `.gitignore`.

## Kết quả trên `kaiwa.mp4` (122 s, 16 câu)

| Metric | Kết quả | Mục tiêu |
|---|---|---|
| Recall (phát hiện câu mới) | 100% (16/16) | ≥ 90% |
| Precision (sự kiện thừa/trùng) | 100% (0 thừa) | ≥ 90% |
| Độ chính xác ký tự OCR | 97.6% (14/16 câu đúng tuyệt đối) | ≥ 95% |
| Sai số timestamp trung bình / lớn nhất | 0.17 s / 0.30 s | ≤ 0.5 s |
| Tên nhân vật | 100% | ≥ 85% |
| Tốc độ (CPU) | 2.2–3.5× thời gian thực | ≥ 1× |

⚠️ Các tham số được tinh chỉnh trên chính video này, nên kết quả có thể lạc quan hơn thực tế. Cần thêm video khác để kiểm tra, nhất là bản quay ở độ phân giải gốc của iPhone (2556×1179).
