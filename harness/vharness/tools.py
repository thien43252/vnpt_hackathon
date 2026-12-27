"""Khai báo công cụ theo chuẩn OpenAI. Công cụ bash phỏng theo mini-swe-agent (MIT)."""
import copy


def _fn(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required}}}


BASH = _fn("bash", "Chạy lệnh bash trong container (heredoc Python dùng được). Trả về stdout+stderr và mã thoát.", {
    "command": {"type": "string"},
    "timeout": {"type": "integer", "description": "giây, mặc định 60, tối đa 180"}}, ["command"])

VIEW = _fn("view_image", "Xem ảnh hoặc trang PDF trong container. Tối đa 6 mục mỗi lần. Dùng crop để phóng to vùng khó đọc.", {
    "items": {"type": "array", "items": {"type": "object", "properties": {
        "path": {"type": "string", "description": "đường dẫn tuyệt đối tới png/jpg/pdf"},
        "page": {"type": "integer", "description": "trang PDF, từ 1"},
        "crop": {"type": "array", "items": {"type": "number"}, "description": "[x0,y0,x1,y1] theo tỉ lệ 0..1"}},
        "required": ["path"]}}}, ["items"])

SCAN = _fn("read_scans", "Chép ra chữ TOÀN BỘ trang của nhiều PDF dạng ảnh và ảnh chụp trong một lần gọi (kèm dấu ✓/✗, chữ gạch ngang, con dấu). Dùng khi có nhiều hơn khoảng 6 trang ảnh; ít hơn hoặc cần nhìn kỹ một chỗ thì dùng view_image. Bản chép cũng được lưu ở /tmp/ban_chep/<đường dẫn gốc>.txt để script đọc.", {
    "paths": {"type": "array", "items": {"type": "string"}, "description": "đường dẫn tệp, thư mục hoặc mẫu như /tmp/dinh_kem/*.pdf"}}, ["paths"])

HAND = _fn("read_handwriting", "Đọc chữ VIẾT TAY trong ảnh hoặc trang quét (phiếu thu, biên lai, đơn viết tay, ghi chú tay): cắt ảnh thành dải phóng to, chép ba lần độc lập. Chính xác hơn hẳn nhìn cả ảnh, nhất là họ tên, dấu tiếng Việt và chữ số. Gọi một lần cho mọi ảnh, cùng lượt với view_image.", {
    "paths": {"type": "array", "items": {"type": "string"}, "description": "đường dẫn tệp, thư mục hoặc mẫu, tối đa 10 trang ảnh"}}, ["paths"])

NOTES = _fn("classify_notes", "Phân loại ghi chú, trạng thái do người gõ tự do theo NGHĨA: nhiều lượt đọc độc lập rồi biểu quyết, chính xác hơn tự phân loại hay lọc bằng từ khóa. Kết quả được lưu thành JSON {ghi chú: nhãn} để script đọc.", {
    "rule": {"type": "string", "description": "NGUYÊN VĂN mọi câu của đề bài và quy chế nói về cách hiểu ghi chú này, kể cả ngoại lệ và ví dụ"},
    "labels": {"type": "array", "items": {"type": "string"}, "description": "các nhãn, gồm cả nhãn cho ghi chú bình thường, ví dụ [\"HUY\", \"CON_HIEU_LUC\"]"},
    "notes": {"type": "array", "items": {"type": "string"}, "description": "mọi giá trị khác nhau của cột, chép nguyên văn"}}, ["rule", "labels", "notes"])

FINISH = _fn("finish", "Kết thúc khi mọi yêu cầu đã hoàn thành và đã kiểm tra.", {
    "summary": {"type": "string", "description": "một câu tóm tắt"}}, ["summary"])

GUI = _fn("gui", "Chạy lần lượt các thao tác trên màn hình desktop ảo, tự chờ trang tải xong rồi trả ảnh màn hình cuối. actions rỗng = chỉ chụp ảnh. Một lần gọi nhận tối đa 6 ảnh: chèn shot để lấy ảnh giữa chừng, read_page để cuộn đọc hết trang.", {
    "actions": {"type": "array", "description": "chạy lần lượt", "items": {"type": "object", "properties": {
        "type": {"type": "string", "enum": ["click", "double_click", "drag", "type", "key", "scroll", "wait", "goto", "shot", "read_page"],
                 "description": "goto = mở địa chỉ trên thanh địa chỉ (text); shot = chụp thêm ảnh tại thời điểm này (kèm zoom [x0,y0,x1,y1] để phóng to một vùng); read_page = chụp rồi cuộn chụp tiếp tới cuối trang hoặc cuối PDF, có báo đã tới cuối hay chưa"},
        "x": {"type": "integer", "description": "một số nguyên"}, "y": {"type": "integer", "description": "một số nguyên"},
        "to_x": {"type": "integer"}, "to_y": {"type": "integer"},
        "text": {"type": "string", "description": "cho type và goto"},
        "keys": {"type": "array", "items": {"type": "string"}, "description": "cho key, ví dụ [\"ctrl\",\"l\"]"},
        "dy": {"type": "integer", "description": "cho scroll: số nấc, dương = xuống, tối đa 10"},
        "zoom": {"type": "array", "items": {"type": "integer"}, "description": "cho shot"},
        "taskbar": {"type": "boolean", "description": "cho click: xác nhận muốn bấm thanh tác vụ desktop ở mép dưới"},
        "pages": {"type": "integer", "description": "cho read_page: số màn hình tối đa, mặc định 4"},
        "seconds": {"type": "number", "description": "cho wait"}}, "required": ["type"]}},
    "zoom": {"type": "array", "items": {"type": "integer"},
             "description": "tùy chọn [x0,y0,x1,y1] pixel: trả về ảnh phóng to vùng này thay cho cả màn hình"}}, ["actions"])

# Phần mềm desktop trong container: không có trình duyệt nên bỏ goto và thanh tác vụ
GUI_X11 = copy.deepcopy(GUI)
_p = GUI_X11["function"]["parameters"]["properties"]["actions"]["items"]["properties"]
del _p["taskbar"]
_p["type"]["enum"].remove("goto")
_p["type"]["description"] = "shot = chụp thêm ảnh tại thời điểm này (kèm zoom [x0,y0,x1,y1] để phóng to một vùng); read_page = chụp rồi cuộn chụp tiếp tại x,y"
_p["text"]["description"] = "cho type"

PLAN = _fn("check_plan", "Gửi kế hoạch cho kiểm soát viên độc lập TRƯỚC khi thực hiện thao tác làm thay đổi dữ liệu trên phần mềm. Bắt buộc gọi một lần, khi đã quyết định xong mọi đối tượng.", {
    "plan": {"type": "string", "description": "Từng đối tượng: quyết định, mã lý do, số liệu và điều khoản làm căn cứ; danh sách thao tác sẽ gửi kèm giá trị từng trường; nội dung tệp kết quả dự kiến"}}, ["plan"])
