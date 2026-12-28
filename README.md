# wuwatr-ios

Công cụ dịch hội thoại tiếng Anh của Wuthering Waves sang tiếng Việt và hiển thị trong cửa sổ Picture-in-Picture trên iPhone. Dự án đang ở giai đoạn prototype.

Không jailbreak, không sửa file game, không đọc bộ nhớ game và không điều khiển game. Công cụ chỉ đọc chữ hiển thị trên màn hình.

| Thư mục | Prototype | Chạy trên |
|---|---|---|
| [p1-pip/](p1-pip/) | P1: website kiểm thử PiP có phụ đề động | Safari trên iPhone |
| [p2-detector/](p2-detector/) | P2: nhận diện câu thoại từ video bằng OCR | Windows (Python) |
| [p3-ios-capture/](p3-ios-capture/) | P3: khả năng chụp màn hình trên iOS | Báo cáo nghiên cứu |

Kế hoạch, tiến độ và báo cáo nằm trong thư mục `../design/` (ngoài repo).

## Chạy nhanh

```powershell
# P1: chạy website trên máy (iPhone cần HTTPS, xem p1-pip/README.md)
cd p1-pip; python -m http.server 8000

# P2: detector
py -3.14 -m venv .venv; .venv\Scripts\pip install -r p2-detector\requirements.txt
winget install UB-Mannheim.TesseractOCR
cd p2-detector
..\.venv\Scripts\python detector.py "path\to\video.mp4"
..\.venv\Scripts\python evaluate.py out\video.events.jsonl ground_truth\video.gt.jsonl
..\.venv\Scripts\python -m unittest test_detector -v
```
