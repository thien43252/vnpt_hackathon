# Việc cần sửa sau lượt b0001 (không sửa harness khi lượt đang chạy)

- `d1.duyet-phieu-chi-gui.s0116`: đúng nhưng mất 566/570 giây. Model bấm lệch ô chọn (y=621, ô thật ở y≈605–612),
  tưởng ô không nhận phím nên thử lại 14 bước (giây 181–448). Hướng sửa chung: khi bấm mà ô không đổi trạng thái,
  phóng to quanh điểm vừa bấm để kiểm tra vị trí trước, rồi mới đổi cách nhập.
- Token V Pro mỗi task của bản này cao hơn các lượt cũ khoảng 25% (15 task đầu: 3,96 triệu so với 3,18 triệu).
- `d3.khoi-phuc-sao-luu.s0105`: SAI trong b0001 (đúng ở p3d3). Model áp dụng nối tiếp mọi chuỗi toàn phần cũ nên còn sót
  12 tệp gia tăng của các chuỗi trước. Hướng sửa chung: khi dựng lại trạng thái từ bản toàn phần và bản gia tăng,
  bắt đầu từ MỘT bản toàn phần hợp lệ mới nhất, trạng thái trước đó bị thay hoàn toàn. Bước kiểm tra (reviewer) cũng bỏ lọt.
- `d2.duyet-chi-quy.s0101`: đúng, nhưng mất 559/570 giây (551 nghìn token vào, bị chặn bởi 53 nghìn token/phút của V Pro).
- `d4.xem-bao-cao.s0101`: SAI trong b0001 (đúng ở p1x). Model đọc đúng cả 3 đáp án, nhưng từ giây 169 mọi cú bấm chuột
  không còn tác dụng (3 cú bấm vào 3 ô đều rơi vào ô 1, nút "Lưu đáp án" bấm 6 lần không ăn), bàn phím vẫn chạy.
  Chưa rõ nguyên nhân; nghi chuột bị kẹt sau thao tác cuộn/kéo ở x=1273. Hướng sửa: thả mọi phím chuột trước mỗi cú bấm,
  và khi bấm nút không ăn thì chuyển sang bàn phím (Tab tới nút rồi phím cách; nút Tk không nhận Enter).
- `d5.don-hang-b2b.s0100`, `s0101`: trả lời cả thư chỉ hỏi giá. Đề mập mờ, chờ điểm portal để biết cách hiểu nào đúng.

## Kết quả b0001 (27/12, 01:32–08:28, key 2)
Điểm portal: 98,5 (nộp 27/12 09:11). Tự chấm: 96/100. 0 lỗi, 0 hết giờ, lâu nhất 566 giây. V Pro 24,0 triệu token, V Flash 0,9 triệu.
Gói: batch_b0001.zip, 21,3 MB, sha256 e690b43748913c384db6cc34fc7855c7470258149abaffabed4e8a5cb4e98d5e, bản harness 1.0-260320d62d.
