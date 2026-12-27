# Việc cần sửa sau lượt b0001 (không sửa harness khi lượt đang chạy)

- `d1.duyet-phieu-chi-gui.s0116`: đúng nhưng mất 566/570 giây. Model bấm lệch ô chọn (y=621, ô thật ở y≈605–612),
  tưởng ô không nhận phím nên thử lại 14 bước (giây 181–448). Hướng sửa chung: khi bấm mà ô không đổi trạng thái,
  phóng to quanh điểm vừa bấm để kiểm tra vị trí trước, rồi mới đổi cách nhập.
- Token V Pro mỗi task của bản này cao hơn các lượt cũ khoảng 25% (15 task đầu: 3,96 triệu so với 3,18 triệu).
- `d3.khoi-phuc-sao-luu.s0105`: SAI trong b0001 (đúng ở p3d3). Model áp dụng nối tiếp mọi chuỗi toàn phần cũ nên còn sót
  12 tệp gia tăng của các chuỗi trước. Hướng sửa chung: khi dựng lại trạng thái từ bản toàn phần và bản gia tăng,
  bắt đầu từ MỘT bản toàn phần hợp lệ mới nhất, trạng thái trước đó bị thay hoàn toàn. Bước kiểm tra (reviewer) cũng bỏ lọt.
- `d2.duyet-chi-quy.s0101`: đúng, nhưng mất 559/570 giây (551 nghìn token vào, bị chặn bởi 53 nghìn token/phút của V Pro).
- `d4.xem-bao-cao.s0101`: SAI trong b0001 (đúng ở p1x). Model đọc đúng cả 3 đáp án nhưng ước lượng tọa độ lệch xuống 35–50 pixel
  (bấm y=768, nút "Lưu đáp án" ở y=719–746), rồi không tự chỉnh được. Đã dựng lại màn hình để xác nhận.
- `d5.don-hang-b2b.s0100`, `s0101`: trả lời cả thư chỉ hỏi giá. Đề mập mờ, chờ điểm portal để biết cách hiểu nào đúng.

## Kết quả b0001 (27/12, 01:32–08:28, key 2)
Điểm portal: 98,5 (nộp 27/12 09:11). Tự chấm: 96/100. 0 lỗi, 0 hết giờ, lâu nhất 566 giây. V Pro 24,0 triệu token, V Flash 0,9 triệu.
Gói: batch_b0001.zip, 21,3 MB, sha256 e690b43748913c384db6cc34fc7855c7470258149abaffabed4e8a5cb4e98d5e, bản harness 1.0-260320d62d.

## Đã sửa sau b0001 (27/12)
- Bấm trượt: gửi kèm ảnh phóng to quanh điểm bấm, có vạch tọa độ thật (`hx.around`, `hx.missed`). Đo bằng `dev/miss_eval.py`:
  bấm lại trúng 25/32 lượt, bản cũ 1/24. Bấm trượt ô nhập rồi gõ luôn thì báo ngay.
- Khôi phục từ bản toàn phần và gia tăng: thêm quy tắc chung vào lời nhắc của người làm và người soát.
- Kiểm lại: `xem-bao-cao.s0101` 2/2 đúng (148 và 204 giây), `duyet-phieu-chi-gui.s0116` 2/2 đúng (226 và 297 giây, trước là 566),
  `khoi-phuc-sao-luu` 12/12 đúng.
- Đã thử và bỏ (đo bằng `dev/click_eval.py`): vẽ thước hoặc lưới lên cả màn hình (trúng 41/80 và 56/80, so với 47/60 khi để nguyên), đổi sang thang tọa độ 0–1000 (44/60).
- Nhầm cổng: phần mềm web chạy ở cổng 8080 nhưng model gõ 8000 (cổng API màn hình ghi trong đề), gặp ở 6/50 lượt giao diện.
  Lượt `v2gk1` của `chon-nha-cung-cap.s0101` hỏng hẳn vì tưởng máy chủ sập rồi ngồi chờ. Nay `gui goto` chặn lần đầu và gửi ảnh
  phóng to thanh địa chỉ; lời nhắc dặn quay lại trang đang chạy thay vì chờ.
- 6 task dài nhất chạy lại bằng đồng hồ thật (`v2dai`): 347–495 giây (b0001: 484–559 giây), kết quả không đổi so với b0001.

## Chạy batch có canh sự cố (27/12, sau lần mất điện 14:33)
- `dev/batch.py` thay cho lệnh `track2 batch run` trần: mất mạng quá 30 giây, pin dưới 12% khi không cắm điện hoặc máy vừa ngủ dậy
  thì ngắt batch như Ctrl-C, chờ ổn rồi `track2 batch resume`. Không ngắt vì lý do nào khác nên không chọn lại kết quả.
- Đã thử bằng agent không gọi model (`dev/idle.py`): giả mất mạng giữa lượt và giết đột ngột mọi tiến trình,
  cả hai lần các lượt đã xong được giữ, chỉ lượt đang dở chạy lại, không sót container.
- Batch thử bị ngắt hai lần vẫn đủ 100 lượt trên 100 task khác nhau, `track2 submit pack` nhận bình thường.
