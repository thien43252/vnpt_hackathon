# vharness: harness Track 2, VNPT AI Hackathon 2026

Lớp agent: `vharness.agent:VAgent` (khai trong `submission.json`).

## Dựng image

Trên Windows, chạy trong terminal WSL (Ubuntu).

```bash
docker build --platform linux/amd64 -t vharness:v1 .
docker save vharness:v1 | gzip > image.tar.gz
```

`dev/package.sh` làm trọn các bước: dựng image, tự kiểm với các giới hạn của vòng 2, đóng `code.zip`, xuất `image.tar.gz` và tính sha256.

## Chạy với kit của BTC

Đặt thư mục `vharness/` vào gốc kit rồi chạy:

```bash
track2 run -p tasks/examples/<tên task> --agent-import-path vharness.agent:VAgent
```

## Cấu trúc

| Đường dẫn | Nội dung |
|---|---|
| `vharness/agent.py` | Vòng lặp agent, gọi model, người soát, rút gọn ngữ cảnh, ghi `trajectory.json` |
| `vharness/prompts.py` | Lời nhắc. Chỉ có quy trình làm việc chung, không có đáp án |
| `vharness/tools.py` | Khai báo công cụ: `bash`, `view_image`, `read_scans`, `read_handwriting`, `classify_notes`, `gui`, `check_plan`, `finish` |
| `vharness/shape.py` | So khung tệp kết quả với mẫu in trong đề (khóa, kiểu, giá trị cho phép, số cột CSV). Chỉ dùng mã, không gọi model |
| `vharness/assets/hx.py` | Tiện ích đưa vào container của task: đọc web, xem ảnh/PDF, tóm tắt tệp, thao tác màn hình |
| `vharness/assets/libs.tar.gz` | Thư viện Python đóng sẵn để dùng khi task không có mạng |
| `dev/` | Dựng thư viện, đóng gói và các bài tự kiểm; không nằm trong image |

`libs.tar.gz` dựng bằng `dev/build_libs.sh`, gồm: openpyxl, pandas, numpy, pypdf, python-docx, Pillow, requests, beautifulsoup4, lxml và các gói phụ thuộc.

## Luồng xử lý một task

1. Đưa `hx.py` và thư viện vào container của task.
2. Đọc trước tài liệu trong `/app` và lướt các trang web nêu trong đề (chỉ GET), tải sẵn tệp đính kèm. Với ứng dụng một trang (JavaScript), đọc mã giao diện để liệt kê API JSON.
   Khi `/app` có từ 10 trang PDF quét trở lên, các trang được ghép thành tờ và chép thành chữ (kèm dấu ✓/✗, chữ gạch bỏ) bằng V Flash trước lượt đầu (hỏng hai lần thì nhờ V Pro); bản chép lưu ở `/tmp/ban_chep`. Tệp gặp sau đó đọc bằng công cụ `read_scans`.
   Chữ viết tay có công cụ riêng `read_handwriting`: cắt ảnh thành dải ngang phóng to, chép ba lượt độc lập, model chính đối chiếu ba bản với ảnh gốc.
3. Model làm việc qua các công cụ, tối đa khoảng 9,5 phút. Gateway không giữ phần suy luận giữa các lượt nên harness chép lại vào lịch sử: bốn lượt mới nhất gần như đủ, cũ hơn thì rút ngắn.
   Task giao diện dùng công cụ `gui`: điều khiển qua API màn hình đề bài công bố, hoặc qua màn hình X11 của chính container (`DISPLAY=:N`) bằng `import`, `xdotool`, `xclip` có sẵn. Khi cú bấm không làm màn hình thay đổi, ảnh trả về có đánh dấu điểm vừa bấm.
   Cột ghi chú, trạng thái do người gõ tự do được liệt kê đủ giá trị ngay từ bước đọc trước. `classify_notes` cho hai lượt đọc độc lập phân loại theo nghĩa, chỗ chưa thống nhất thì đọc thêm lượt nữa rồi lấy đa số; script tra bảng kết quả.
   Thư viện web nhắc khi model mới lấy một trang của danh sách nhiều trang, và khi bộ lọc trên địa chỉ không có tác dụng (sai tên hoặc sai mẫu ngày).
4. Trước thao tác làm thay đổi dữ liệu trên web, kế hoạch được một lượt gọi model độc lập soát (`check_plan`).
   `web.post` tự trả lời trang hỏi lại trước khi lưu và không gửi lại yêu cầu giống hệt đã thành công, để mỗi thao tác chỉ ghi một lần. Trước khi gửi, tên trường được so với biểu mẫu thật; yêu cầu ghi gửi thẳng bằng `requests` bị chặn và chuyển sang `web.post`. Trang hỏi lại kèm cảnh báo thì chuyển cho model quyết định.
5. Mỗi khi tệp kết quả được ghi, và trước khi kết thúc, `shape.py` so khung với mẫu trong đề; lệch thì báo đúng chỗ lệch để model sửa. Thiếu hẳn tệp đề yêu cầu thì `finish` bị giữ lại.
6. Trước khi kết thúc, một lượt gọi model với ngữ cảnh mới liệt kê từng quy tắc của đề, đối chiếu với kết quả rồi kết luận. Lượt soát bị cắt giữa chừng thì được chốt lại bằng một lượt ngắn.

## Mã nguồn mở đã dùng

- mini-swe-agent (MIT): thiết kế vòng lặp và công cụ bash.
- Harbor 0.27.0, gồm Terminus-2 (Apache-2.0): kết nối gateway, định dạng trajectory.
