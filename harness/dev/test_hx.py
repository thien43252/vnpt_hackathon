"""Kiểm hx.py bằng máy chủ giả: cookie qua chuyển hướng, chặn gửi trùng, bảng nhiều trang, ô chọn, biểu mẫu, ứng dụng một trang.
Chạy trong container của task: docker exec -i -e PYTHONPATH=/tmp/.hx/lib xdev-main python3 - /tmp/.hx/hx.py < dev/test_hx.py"""
import contextlib, html, http.server, io, json, os, re, shutil, sys, tempfile, threading, urllib.parse
from pathlib import Path
d = Path(tempfile.mkdtemp()); shutil.copy(sys.argv[1] if len(sys.argv) > 1 else "/src/vharness/assets/hx.py", d); sys.path.insert(0, str(d))
SENT, ASKED = [], []
HTML = "<table><tr><th>Mã</th><th>Tên</th></tr><tr><td><a href='/a/1'>A1</a></td><td>Bút &amp; vở</td></tr></table><form method=post action='/send'><input type=hidden name=t value=9><select name=l><option value=X selected>Lỗi</option></select><textarea name=b></textarea><button name=ok value=1>Gửi</button></form>"
def paged(n):      # 3 trang, mỗi trang 2 dòng dữ liệu và một dòng nhập mới; cột TT là ô chọn; 12 trường SL[...]
    rows = "".join(f"<tr><td>M{n}{i}</td><td><select name='TT[M{n}{i}]'><option value=A>Mở</option><option value=B selected>Đóng</option></select></td></tr>" for i in "ab")
    return ("<table><tr><th>Mã</th><th>TT</th></tr>" + rows + "<tr><td>dòng mới</td><td><input name=ngoai form=f1></td></tr></table><form method=post action=/luu id=f1><textarea name=trong></textarea>" + "".join(f"<input name='SL[{i}]'>" for i in range(12))
            + "<input name='MOI[A]'><input name='MOI[B]'><input name='MOI[C]'></form>" + "".join(f"<a href='/ds?m=1&trang={i}'>{i}</a>" for i in (1, 2, 3) if i != n))
JS = """const a = (p, b) => fetch(p); a(`/api/v1/don/${encodeURIComponent(id)}`); list("/api/v1/don", 1);
const w = dialog([{ name: "soLuong", label: "Số lượng" }], (v) => a(`/api/v1/don/${enc}/sua`, v));"""
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, c, b="", **h):
        b = b.encode(); self.send_response(c); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        for k, v in h.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        if u.path.startswith("/thu/"): return self.out(200, f"<p>thư</p><a href='/tep?thu={u.path[5:]}&ten=don.csv'>don.csv</a><a href='/ds'>danh sách</a>")
        if u.path == "/tep":
            self.send_response(200); self.send_header("Content-Type", "text/csv"); self.end_headers(); return self.wfile.write(f"ma,sl\nSP{q['thu']},5".encode())
        if u.path == "/ds": return self.out(200, paged(int(q.get("trang", 1))))
        if u.path == "/hai-bang":      # danh sách chia trang kèm một bảng phụ dài hơn, giống nhau ở mọi trang
            n = int(q.get("trang", 1)); phu = "".join(f"<tr><td>P{i}</td></tr>" for i in range(5))
            return self.out(200, "6 dòng<table><tr><th>Mã</th></tr>" + "".join(f"<tr><td>K{n}{i}</td></tr>" for i in "ab") + f"</table><table><tr><th>Phụ</th></tr>{phu}</table>" + "".join(f"<a href='?trang={i}'>{i}</a>" for i in (1, 2, 3) if i != n))
        if u.path == "/loc":      # danh sách có ô lọc; lặng lẽ bỏ qua tham số lạ (chép lại vào ô ẩn) và ngày sai mẫu dd.mm.yyyy
            n, tu = int(q.get("trang", 1)), q.get("tu", ""); a = [f"L{i}" for i in range(6)][-2 if re.fullmatch(r"\d\d\.\d\d\.\d{4}", tu) else 0:]; la = "".join(f"<input type=hidden name={k} value='{v}'>" for k, v in q.items() if k not in ("tu", "trang", "m"))
            q.pop("trang", 0); return self.out(200, f"<a href='/loc?m=khac'>khác</a>{len(a)} dòng<form action=/loc><input type=hidden name=m value=kho>{la}<input name=tu value='{tu}' placeholder='dd.mm.yyyy'><button>Lọc</button></form><table><tr><th>Mã</th></tr>" + "".join(f"<tr><td>{x}</td></tr>" for x in a[n * 2 - 2:n * 2]) + "</table>"
                + "".join(f"<a href='/loc?{urllib.parse.urlencode({**q, 'trang': i})}'>{i}</a>" for i in range(1, len(a) // 2 + 1) if i != n))
        if u.path == "/spa": return self.out(200, "<div id=app>Đang tải</div><script src='/app.js'></script>")
        if u.path == "/app.js": return self.out(200, JS)
        if u.path == "/api/v1/don":
            o = int(q.get("offset", 0)); return self.js({"items": [{"id": f"D{i}"} for i in range(o, min(o + 4, 10))], "total": 10, "nextOffset": o + 4 if o + 4 < 10 else None})
        if u.path.startswith("/api/v1/don/"): return self.js({"id": u.path[12:], "canEdit": True})
        self.out(200, HTML) if "session=abc" in self.headers.get("Cookie", "") else self.out(401, "chưa đăng nhập")
    def js(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode(); q = dict(urllib.parse.parse_qsl(body, keep_blank_values=True))
        if self.path.startswith("/hoi") and "xac_nhan" not in q:      # phần mềm hỏi lại trước khi lưu, có trang kèm cảnh báo
            ASKED.append(body); note = "<p>Cảnh báo: phiếu này vượt hạn mức.</p>" if "canh-bao" in self.path else ""
            return self.out(200, f"<h1>Xác nhận thao tác</h1><p>Bạn sắp duyệt.</p>{note}<form method=post action='{self.path}'>" + "".join(f"<input type=hidden name='{k}' value='{html.escape(v)}'>" for k, v in q.items()) + "<input type=hidden name=xac_nhan value=1><button>Xác nhận</button></form><table><tr><th>Lý do</th></tr><tr><td>trùng đơn</td></tr></table>")
        SENT.append(body); self.out(303, Location="/mail")
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
Path("/app").mkdir(exist_ok=True); Path("/app/.session").write_text("session=abc")
(d / "base_url").write_text(f"http://127.0.0.1:{s.server_port}/mail")
from hx import web
p = web.get("/mail"); print(p)
assert p.tables == [[{"Mã": "A1", "Tên": "Bút & vở", "_links": ["/a/1"]}]]
try: web.post("/send", {"b": "x"}); raise SystemExit("thiếu trường t, l: phải chặn")      # trường ẩn và ô chọn chưa gửi
except RuntimeError as e: assert "['l', 't']" in str(e) and not SENT, e
try: web.post("/send", {"t": 9, "l": "X", "bb": "x"}); raise SystemExit("sai tên trường: phải chặn")
except RuntimeError as e: assert "['bb']" in str(e) and "['b']" in str(e) and not SENT, e
import requests, hx
if not hasattr(requests.Session.request, "__wrapped__") and requests.Session.request.__module__ != "hx": hx.guard(requests.Session)
try: requests.post(web.base, data={"b": 1}); raise SystemExit("phải chặn requests.post")
except RuntimeError as e: assert "web.post" in str(e) and not SENT
assert "<<FORM POST /send" in str(p) and "t:hidden='9'" in str(p) and "X=Lỗi*" in str(p)
r = web.post("/send", {"b": "x", "t": 9, "l": "X"}); assert r.status == 200 and "303" in str(r), r
again = web.post("/send", {"b": "x", "t": 9, "l": "X"}); assert again.status == 200 and "Bút" in again and again.tables == r.tables
assert len(SENT) == 1 and len(web.many(["/1", "/2"])) == 2
rows = web.all("/ds?m=1"); assert [r["Mã"] for r in rows] == ["M1a", "M1b", "M2a", "M2b", "M3a", "M3b"] and rows[0]["TT"] == "Đóng", rows
def noi(f, *x):      # chạy và lấy cả lời nhắc in ra stderr
    e = io.StringIO()
    with contextlib.redirect_stderr(e): r = f(*x)
    return r, e.getvalue()
r, e = noi(web.all, "/loc?m=kho&tu=01/12/2026"); assert len(r) == 6 and e.count("CHÚ Ý") == 1 and "tu='01/12/2026'" in e and "dd.mm.yyyy" in e, (r, e)      # sai mẫu ngày: nhắc đúng một lần dù qua nhiều trang
r, e = noi(web.all, "/loc?m=kho&tu=01.12.2026"); assert len(r) == 2 and not e, (r, e)
r, e = noi(web.all, "/loc?m=kho&from=2026-12-01"); assert len(r) == 6 and e.count("CHÚ Ý") == 1 and "không có ô lọc tên 'from'" in e, (r, e)
r, e = noi(lambda: web.get("/loc?m=kho").tables); assert len(r[0]) == 2 and "trang 1/3" in e, (r, e)      # .tables của trang đầu: phải nhắc còn trang sau
r, e = noi(lambda: web.get("/loc?m=kho&trang=2").tables); assert not e, e
assert "(mẫu dd.mm.yyyy)" in str(web.get("/loc?m=kho"))
assert [r["Mã"] for r in web.all("/hai-bang")] == ["K1a", "K1b", "K2a", "K2b", "K3a", "K3b"], web.all("/hai-bang")
t = str(web.get("/ds")); assert "tổng 12 trường dạng SL[*]" in t and "MOI[C]" in t and "M1a | Đóng" in t and "ngoai:input" in t and "trong:textarea" in t, t
import hx, datetime
D = datetime.date
assert hx.han("29/04/2026", 7, nghi=["30/04/2026", "2026-05-01"]) == D(2026, 5, 12) and hx.han("29.08.2026", 2, ["01/09/2026", "02/09/2026"], (6,)) == D(2026, 9, 3) and hx.han(D(2026, 5, 9), 5, cuoi_tuan=()) == D(2026, 5, 14)
b = hx.crawl(web.base.replace("/mail", "/spa")); print(b)
assert "tổng 10 dòng" in b and "mẫu D0" in b and "POST /api/v1/don/{id}/sua" in b and "soLuong" in b
assert [r["id"] for r in web.all("/api/v1/don")] == [f"D{i}" for i in range(10)]
n = len(SENT); web.post("/api/v1/don/D1/sua", {"soLuong": 1}); web.post("/api/v1/don/D1/sua", {"soLuong": 2}); assert SENT[n:] == ['{"soLuong": 1}', '{"soLuong": 2}'], SENT[n:]
web.post("/api/v1/don/D1/sua", {"soLuong": 2}); assert len(SENT) == n + 2
(d / "json_api").unlink(missing_ok=True); n = len(SENT); m = {"ma": "P1", "ly_do": "a \"b\"\ndòng 2", "trong": ""}
try: web.post("/hoi", m); raise SystemExit("chưa thấy biểu mẫu: phải chặn")
except RuntimeError as e: assert "chưa thấy biểu mẫu" in str(e) and len(SENT) == n
(d / "warned.jsonl").write_text((d / "warned.jsonl").read_text().replace(str(os.getpid()), "0"))      # như lượt chạy sau: gửi y nguyên thì cho qua
for _ in range(2): assert "303" in str(web.post("/hoi", m)) or _      # hỏi lại: tự xác nhận đúng một lần; gửi lại thì bỏ qua
web.post("/hoi", {**m, "xac_nhan": "1"}); assert len(ASKED) == 1 and len(SENT) == n + 1 and "xac_nhan=1" in SENT[-1], (ASKED, SENT[n:])
web.post("/hoi", m, force=True); assert len(SENT) == n + 2
p = web.post("/hoi?canh-bao", {"ma": "P2"}); assert "Xác nhận thao tác" in p and len(SENT) == n + 2      # có cảnh báo: để model quyết định
web.post("/hoi?canh-bao", {"ma": "P2", "xac_nhan": "1"}); assert len(SENT) == n + 3
n = len(SENT)      # ngày viết thiếu ngay trước giờ: chặn trước khi gửi; ngày đủ thì không chạm tới
for x in ("Lịch: 2026-08 08:30-09:30", "Hẹn 06/2026 14:00", "từ 2026/6, 9h30"):
    try: hx._check_dates({"b": x}); raise SystemExit("phải chặn: " + x)
    except RuntimeError as e: assert "CHƯA GỬI" in str(e)
for x in ("Lịch: 2026-06-08 08:30-09:30", "08/06/2026 08:30", "2026-06-08T08:30", "Kỳ 2026-08, tổng 12 phiếu", "8.6.2026, 9h30", "tháng 06/2026: 30 đơn"): hx._check_dates({"b": x, "n": 5, "k": None})
hx._check_dates(None); hx._check_dates([{"a": 1}])
try: web.post("/send", {"b": "lúc 2026-08 08:30", "t": 9, "l": "X"}); raise SystemExit("phải chặn trước khi gửi")
except RuntimeError: assert len(SENT) == n
f = web.files(web.many(["/thu/7", "/thu/8"])); print(f); assert "SP7,5" in f and "SP8,5" in f and f.count("đã tải về") == 2, f
assert len(set(l.split("đã tải về ")[1] for l in f.splitlines() if "đã tải về" in l)) == 2, f
assert "không có liên kết" in web.files("/ds")
assert "TT: Hủy" in hx.render(__import__("bs4").BeautifulSoup("<form><div>TT: <select name=T><option>Mới</option><option selected>Hủy</option></select></div></form>", "lxml"))      # ô chọn ngoài bảng
# cột gõ tự do và chú thích trong ngoặc phải được liệt kê đủ; cột tên người, số tiền thì không
rows = [["Họ tên", "Tiền", "Ghi chú", "Đơn"]] + [[f"Nguyễn Văn {c}", "1.200.000 đ", n, o] for c, n, o in zip("ABCDE", ["chưa duyệt xong", "không hủy phiếu", "khách trả lại", "đã duyệt", "không hủy phiếu"], ["#1 (khách bỏ)", "#2 (đã giao)", "#3 (COD)", "#4 (giao lại lần 2)", "#5"])]
f = hx.free_text(rows); assert len(f) == 2 and "'Ghi chú'" in f[0] and "4 giá trị" in f[0] and "'không hủy phiếu' x2" in f[0] and "'giao lại lần 2'" in f[1], f
(d / "g.csv").write_text("\n".join(";".join(r) for r in rows), "utf-8"); assert "classify_notes" in hx.summarize(d / "g.csv", 9000)
# cú bấm trượt: báo rõ kèm ảnh phóng to có vạch; gõ ngay sau cú bấm trượt cũng phải báo; cú bấm có tác dụng thì không báo gì
from PIL import Image, ImageDraw
class Gia(hx.Screen):
    im = Image.new("RGB", (1280, 720), "white")
    def __init__(self, base): self.shots, self.notes = [], []
    def grab(self): return Gia.im.copy()
    def act(self, a):
        if a["type"] == "click" and 100 <= a["x"] <= 200 and 100 <= a["y"] <= 130: ImageDraw.Draw(Gia.im).rectangle([100, 100, 200, 130], fill="blue")
that, hx.Screen = hx.Screen, Gia
r = hx.gui({"base": "x", "actions": [{"type": "click", "x": 150, "y": 160}]}); assert "tại (150, 160) KHÔNG làm màn hình thay đổi" in r["note"] and len(r["shots"]) == 2 and "phóng to quanh" in r["shots"][0]["note"], r["note"]
r = hx.gui({"base": "x", "scale": 1000, "actions": [{"type": "click", "x": 990, "y": 10}, {"type": "key", "keys": ["ctrl", "a"]}, {"type": "type", "text": "a"}]}); assert r["note"].count("CHÚ Ý: cú bấm tại (990, 10)") == 1 and len(r["shots"]) == 2, r["note"]
r = hx.gui({"base": "x", "actions": [{"type": "click", "x": 150, "y": 115}, {"type": "type", "text": "a"}]}); assert r["note"] == "ok" and len(r["shots"]) == 1, r["note"]
DI = []; Gia.act, bam = lambda self, x: DI.append(x.get("text") or x["type"]), Gia.act      # cổng của API màn hình: hỏi lại đúng một lần; cổng khác thì mở luôn
def mo(u):
    DI.clear(); Gia.__init__ = lambda self, b: self.__dict__.update(base=b, shots=[], notes=[]); return hx.gui({"base": "http://gui.local:8000", "actions": [{"type": "goto", "text": u}]})
assert "http://mail.local:8080/thu" in DI if mo("http://mail.local:8080/thu") else 0
r = mo("mail.local:8000/thu"); assert "CHƯA mở: cổng 8000" in r["note"] and not DI and "thanh địa chỉ" in r["shots"][0]["note"], (r["note"], DI)
r = mo("http://mail.local:8000/thu"); assert r["note"] == "ok" and "http://mail.local:8000/thu" in DI, (r["note"], DI)
assert "API điều khiển màn hình" in mo("http://gui.local:8000/x")["note"] and not DI
hx.Screen, that.scale = that, 0
print("OK")
