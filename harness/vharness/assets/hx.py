"""Tiện ích chạy TRONG container của task: đọc web, xem ảnh, tóm tắt tệp, thao tác màn hình qua API đề bài công bố."""
import base64, io, json, os, re, shutil, subprocess, sys, time, unicodedata, urllib.parse
from collections import Counter
from pathlib import Path

HOME = Path(__file__).parent


class Page:
    def __init__(self, r):
        self.r, self.status, self.url, self.html = r, r.status_code, r.url, r.text
        self.status_code, self.text, self.content, self.ok = r.status_code, r.text, r.content, r.ok

    @property
    def soup(self):
        from bs4 import BeautifulSoup
        return BeautifulSoup(self.html, "lxml")

    @property
    def tables(self):
        """Mỗi bảng là list[dict] theo tiêu đề cột; khóa '_links' là các href trong dòng."""
        out, at = self.rows(), urllib.parse.urlsplit(self.url)
        top, base = _last(self) if out else (1, None)
        if base and not re.search(rf"[?&]{re.escape(base[1])}=", self.url) and self.url not in _TOLD:
            _TOLD.add(self.url)
            _say(f"[CHÚ Ý: đây mới là trang 1/{top} của danh sách, .tables chỉ có {max(map(len, out))} dòng của trang này; kết luận \"không có\" từ đây là sai. Lấy đủ mọi trang: web.all({at.path + ('?' + at.query if at.query else '')!r})]")
        return out

    def rows(self):
        """Các bảng của riêng trang này."""
        out = []
        for t in self.soup.find_all("table"):
            rows = [(r.find_all(["td", "th"], recursive=False), [a["href"] for a in r.find_all("a", href=True)]) for r in t.find_all("tr")]
            rows = [r for r in rows if r[0]]
            if not rows:
                continue
            head = [_cell(c) or f"cot{i + 1}" for i, c in enumerate(rows[0][0])]
            if not all(c.name == "th" for c in rows[0][0]):
                head = [f"cot{i + 1}" for i in range(max(len(r[0]) for r in rows))]
            else:
                rows = rows[1:]
            out.append([{**dict(zip(head, (_cell(c) for c in cells))), **({"_links": ln} if ln else {})} for cells, ln in rows])
        return out

    @property
    def lines(self):
        return render(self.soup)

    def json(self):
        return self.r.json()

    def __contains__(self, text):
        return text in self.html or text in str(self)

    def __str__(self):
        head = f"[{self.status}] {self.url}\n"
        if self.r.history:
            head = f"[{self.r.history[0].status_code} -> chuyển hướng -> {self.status}] {self.url}\n"
        kind = self.r.headers.get("content-type", "")
        if "html" not in kind:
            return head + (self.html if "text" in kind or "json" in kind or "xml" in kind else f"({kind}, {len(self.r.content)} byte; dùng web.raw)")
        return head + self.lines


def _value(e):
    """Giá trị đang chọn hoặc đang điền của một ô nhập nằm trong bảng."""
    if e.name == "select":
        o = e.find("option", selected=True) or e.find("option")
        return o.get_text(" ", strip=True) if o else ""
    if e.name == "button" or e.get("type") in ("hidden", "submit", "reset", "button"):
        return ""
    if e.get("type") in ("checkbox", "radio"):
        return "[x]" if e.has_attr("checked") else "[ ]"
    return e.get_text() if e.name == "textarea" else e.get("value", "")


def _cell(c):
    """Chữ trong ô bảng; ô nhập hoặc ô chọn thì lấy giá trị hiện tại."""
    if not c.find(["select", "input", "textarea"]):
        return c.get_text(" ", strip=True)
    from bs4 import BeautifulSoup
    c = BeautifulSoup(str(c), "lxml")
    for e in c.find_all(["select", "input", "textarea"]):
        e.replace_with(f" {_value(e)} ")
    return " ".join(c.get_text(" ", strip=True).split())


def _fields(form, soup):
    """Danh sách trường của biểu mẫu; hàng loạt trường cùng dạng như SL[mã] chỉ nêu vài trường đầu."""
    groups, inputs = {}, ["input", "select", "textarea", "button"]
    linked = soup.find_all(inputs, attrs={"form": form["id"]}) if form.get("id") else []      # trường nằm ngoài thẻ form nhưng gắn bằng thuộc tính form=
    inside = form.find_all(inputs)
    for e in inside + [e for e in linked if not any(e is x for x in inside)]:
        groups.setdefault(re.sub(r"\[[^\]]*\]|\d+", "[*]", e.get("name") or ""), []).append(e)
    out = []
    for k, es in groups.items():
        many = "[*]" in k and len(es) > 8
        out += [_field(e) for e in (es[:2] if many else es)] + ([f"... tổng {len(es)} trường dạng {k}, mỗi dòng của bảng một trường"] if many else [])
    return out


PAGER = re.compile(r"\W*\d*\W*|\W*(trang )?(sau|trước|cuối|đầu|tiếp|next|prev|previous|last|first)\W*", re.I)


def _field(e):
    name, kind = e.get("name"), e.get("type", e.name)
    if e.name == "select":
        opts = [f"{o.get('value', o.get_text(strip=True))}={o.get_text(' ', strip=True)}" + ("*" if o.has_attr("selected") else "") for o in e.find_all("option")]
        return f"{name}:select({' ; '.join(opts)})"
    value = e.get_text() if e.name == "textarea" else e.get("value", "")
    extra = "".join(f" {a}" for a in ("checked", "required", "disabled") if e.has_attr(a))
    label = f" «{e.get_text(' ', strip=True)}»" if e.name == "button" else ""
    hint = f" (mẫu {e['placeholder'][:40]})" if e.get("placeholder") else ""
    return f"{name}:{kind}={value!r}{extra}{hint}{label}"


def render(soup, max_rows=400):
    """HTML -> văn bản gọn, giữ bảng, liên kết và biểu mẫu."""
    from bs4 import NavigableString
    for t in soup(["script", "style", "svg", "noscript", "head"]):
        t.decompose()
    for f in soup.find_all("form"):
        f.insert_before(NavigableString(f"\n<<FORM {f.get('method', 'get').upper()} {f.get('action', '')} | {' | '.join(_fields(f, soup))}>>\n"))
    for e in soup.find_all(["input", "select", "textarea", "button"]):
        e.replace_with(NavigableString(f" {_value(e)} "))      # ô chọn ngoài bảng (ví dụ trạng thái đơn) cũng phải thấy giá trị đang chọn
    pages = [a for a in soup.find_all("a", href=True) if a.get_text(strip=True).isdigit() and not a.find_parent("table")]
    for a in pages[1:-1]:      # hàng số trang dài: chỉ giữ số đầu và số cuối
        a.replace_with(" … " if a is pages[1] else "")
    for i in soup.find_all("img"):
        i.replace_with(f"(ảnh {i.get('src')} {i.get('alt', '')})")
    for a in soup.find_all("a"):
        a.replace_with(f"[{a.get_text(' ', strip=True)}]({a.get('href', '')})")
    for t in soup.find_all("table"):
        rows = t.find_all("tr")
        if len(rows) > max(max_rows, 8) + 1:
            for r in rows[max_rows + 1:]:
                r.decompose()
            t.insert_after(NavigableString(f"\n...(bảng có tổng {len(rows) - 1} dòng, dùng p.tables để lấy đủ)\n"))
    for row in soup.find_all("tr"):
        row.replace_with("\n" + " | ".join(c.get_text(" ", strip=True) for c in row.find_all(["td", "th"])) + "\n")
    for t in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "br", "dt", "section", "pre", "tr"]):
        t.insert_before("\n")
    for t in soup.find_all(["span", "label", "small", "dd"]):
        t.insert_before(": " if t.name == "dd" else " ")
    lines = (re.sub(r"[ \t\xa0]+", " ", x).strip() for x in soup.get_text().splitlines())
    return "\n".join(x for x in lines if x)


def _say(text):
    print(text, file=sys.stderr, flush=True)


def _key(u, data, kw):
    pairs = data.items() if hasattr(data, "items") else data or []
    pairs = [("", pairs)] if isinstance(pairs, (str, bytes)) else pairs
    return json.dumps([u, sorted((str(k), str(v)) for k, v in pairs), json.dumps(kw, sort_keys=True, default=str)], ensure_ascii=False)


def _replay(old):
    import requests
    r = requests.Response()
    r.status_code, r.url, r.encoding, r._content = old["status"], old["url"], "utf-8", old["text"].encode("utf-8")
    r.headers["content-type"] = old["type"]
    return Page(r)


def _general(name):
    return re.sub(r"\[[^\]]*\]", "[*]", str(name))


def _action(u):
    """Địa chỉ nhận biểu mẫu, bỏ mã cụ thể: /don/DH-12/huy -> /don/#/huy."""
    return "/".join("#" if re.search(r"\d", x) else x for x in urllib.parse.unquote(urllib.parse.urlsplit(u).path).split("/"))


_FORMS = {}


def _known():
    if not _FORMS and (HOME / "forms.jsonl").exists():
        for d in map(json.loads, (HOME / "forms.jsonl").read_text("utf-8").splitlines()):
            _FORMS[d["action"], tuple(sorted(d["fields"]))] = d
    return _FORMS


_SEEN = set()


_TOLD = set()


def _last(page):
    """Số trang cuối của danh sách và (liên kết, tên tham số) để sang trang; (1, None) nếu chỉ có một trang."""
    top, base = 1, None
    for a in page.soup.find_all("a", href=True):
        text = a.get_text(strip=True)
        if text.isdigit() and int(text) > top:
            u = urllib.parse.urljoin(page.url, a["href"])
            for k, v in urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query):
                if v == text:
                    top, base = int(v), (u, k)
    return top, base


def _size(page):
    """Dấu nhận biết một danh sách: tổng số dòng nếu trang ghi, cùng nội dung trang đầu."""
    if "json" in page.r.headers.get("content-type", ""):
        d = page.json()
        rows = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), None) if isinstance(d, dict) else None
        total = next((d[k] for k in ("total", "count", "tong", "tong_so") if isinstance(d.get(k), int)), None) if isinstance(d, dict) else None
        return None if rows is None else (total if total is not None else len(rows), str(rows))
    said = re.search(r"(\d[\d.]*) (?:dòng|bản ghi|kết quả|mục)\b", str(page))
    rows = max(page.rows(), key=len, default=[])
    return (int(said[1].replace(".", "")) if said else len(rows), str([{k: v for k, v in r.items() if k != "_links"} for r in rows]))


def _check_query(page, fetch):
    """Phần mềm thường lặng lẽ bỏ qua tham số lọc sai tên hoặc sai định dạng rồi trả về danh sách chưa lọc: báo cho biết."""
    at, kind = urllib.parse.urlsplit(page.url), page.r.headers.get("content-type", "")
    query = urllib.parse.parse_qsl(at.query)
    if not query or page.status != 200 or len(_TOLD) > 40 or not ("html" in kind or "json" in kind):
        return page
    where, boxes = at.path, None
    if "json" in kind:
        test = {k for k, _ in query if not re.fullmatch(r"page|trang|limit|size|per_?page|pageSize|offset|cursor|after|sort\w*|order\w*", k, re.I)}
    else:
        soup = page.soup
        full = lambda x: urllib.parse.urlsplit(urllib.parse.urljoin(page.url, x or page.url))
        inputs = [e for f in soup.find_all("form") if f.get("method", "get").lower() == "get" and full(f.get("action")).path == at.path for e in f.find_all(["input", "select", "button"]) if e.get("name")]
        if not inputs or not soup.find("table"):
            return page
        boxes = {e["name"]: f"; ô lọc này ghi mẫu {e['placeholder']!r}" if e.get("placeholder") else "" for e in inputs if e.name != "button" and e.get("type") not in ("hidden", "submit")}
        links = [(a.get_text(strip=True).isdigit(), dict(urllib.parse.parse_qsl(full(a["href"]).query, keep_blank_values=True))) for a in soup.find_all("a", href=True) if full(a["href"]).path == at.path]
        links = {k for number, d in links if not dict(query).items() <= d.items() or d == dict(query) and not number for k in d}      # liên kết sang trang chép lại nguyên tham số đang dùng thì không tính
        test = {k for k, _ in query if k in boxes or k not in links}
        where += str(sorted(x for x in query if x[0] not in test and not x[1].isdigit()))      # bỏ số trang để mỗi danh sách chỉ nhắc một lần
    size = None
    for k, v in query:
        mark = (where, k, re.sub(r"\d+", "9", re.sub(r"[^\W\d_]+", "a", v)))      # cùng dạng giá trị chỉ thử một lần
        if k not in test or mark in _TOLD:
            continue
        _TOLD.add(mark)
        try:
            size = size or _size(page)
            same = size and size[0] and _size(fetch(at._replace(query=urllib.parse.urlencode([x for x in query if x[0] != k])).geturl())) == size
        except Exception:
            return page
        if same:
            why = "" if boxes is None else boxes[k] if k in boxes else f"; trang không có ô lọc tên {k!r}, chỉ có {sorted(boxes)}"
            _say(f"[CHÚ Ý: {k}={v!r} không làm danh sách thay đổi (vẫn {size[0]} dòng){why}. Phần mềm lặng lẽ bỏ qua tham số sai tên hoặc sai định dạng: xem lại cột tương ứng trước khi kết luận, hoặc tự lọc bằng Python trên web.all(...)]")
    return page


def _learn(page, loose=False):
    """Ghi nhớ các biểu mẫu POST đã gặp để kiểm tên trường trước khi gửi. loose: trang trả về sau khi gửi (hỏi lại, báo lỗi), không bắt buộc trường nào."""
    html = page.html
    if "<form" not in html or "html" not in page.r.headers.get("content-type", ""):
        return page
    mark = hash((tuple(sorted({_general(x) for x in re.findall(r"""name=["']?([^"' >]+)""", html)})), tuple(sorted({_action(x) for x in re.findall(r"""action=["']?([^"' >]+)""", html)}))))
    if mark in _SEEN:
        return page
    _SEEN.add(mark)
    soup, tags = page.soup, ["input", "select", "textarea", "button"]
    for f in soup.find_all("form"):
        if f.get("method", "get").lower() != "post":
            continue
        fields = {}
        for e in f.find_all(tags) + (soup.find_all(tags, attrs={"form": f["id"]}) if f.get("id") else []):
            if e.get("name"):
                kind = "nút" if e.name == "button" else e.get("type", e.name)
                fields.setdefault(_general(e["name"]), "tùy chọn" if loose or kind in ("nút", "submit", "checkbox", "radio", "file", "image") or e.has_attr("disabled") or "[" in e["name"] else kind)
        d = {"action": _action(urllib.parse.urljoin(page.url, f.get("action") or page.url)), "fields": fields}
        if _known().setdefault((d["action"], tuple(sorted(fields))), d) is d:
            with open(HOME / "forms.jsonl", "a", encoding="utf-8") as out:
                out.write(json.dumps(d, ensure_ascii=False) + "\n")
    return page


def _check_fields(u, data):
    """So tên trường sắp gửi với biểu mẫu thật: phần mềm thường lặng lẽ bỏ qua trường sai tên. Chặn một lần; lượt chạy sau gửi y nguyên thì cho qua."""
    known = _known()
    if not known or not (hasattr(data, "items") or data is None):
        return
    sent, same = {_general(k) for k, v in (data or {}).items() if v is not None}, [d["fields"] for (a, _), d in known.items() if a == _action(u)]
    if same:
        need = lambda f: {k for k, kind in f.items() if kind != "tùy chọn"}
        best = min(same, key=lambda f: (len(sent - set(f)), len(need(f) - sent)))
        wrong, lack = sorted(sent - set(best)), sorted(need(best) - sent)
        if not wrong and not lack:
            return
        why = "; ".join(x for x in (wrong and f"trường không có trong biểu mẫu: {wrong}", lack and f"trường của biểu mẫu mà chưa gửi: {lack} (không dùng thì để chuỗi rỗng hoặc giá trị mặc định)", f"biểu mẫu gồm: {best}") if x)
    else:
        why = "chưa thấy biểu mẫu nào gửi về địa chỉ này; mở trang có biểu mẫu bằng web.get để lấy đúng địa chỉ và tên trường"
    log, mark = HOME / "warned.jsonl", json.dumps([_action(u), sorted(sent)], ensure_ascii=False)
    past = [json.loads(x) for x in log.read_text("utf-8").splitlines()] if log.exists() else []
    if any(m == mark and pid != os.getpid() for m, pid in past):
        return
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps([mark, os.getpid()], ensure_ascii=False) + "\n")
    text = f"CHƯA GỬI, dữ liệu không khớp biểu mẫu của {urllib.parse.urlsplit(u).path}: {why}. Sửa lại rồi chạy lại script. Nếu đã kiểm và chắc chắn đúng, chạy lại y nguyên sẽ được gửi."
    raise RuntimeError(text)


def _check_dates(data):
    """Ngày bị thiếu một phần ngay trước giờ (2026-08 08:30, 08/2026 08:30) luôn là gõ nhầm; thư, phiếu đã gửi thì không sửa được nên chặn từ trước."""
    text = "\n".join(str(v) for v in data.values()) if hasattr(data, "values") else str(data or "")
    bad = re.findall(r"(?<![\d/.-])(?:20\d\d[-/.]\d{1,2}|\d{1,2}[-/.]20\d\d)[ T,]+\d{1,2}[:h]\d\d", text)
    if bad:
        raise RuntimeError(f"CHƯA GỬI: ngày viết thiếu trong nội dung: {bad[:3]}. Lấy ngày từ kết quả đã tính thay vì gõ tay, kiểm các nội dung còn lại rồi chạy lại cả script (yêu cầu nào đã gửi thành công sẽ tự được bỏ qua).")


def guard(session):
    """Gọi khi thư viện requests được nạp: mọi yêu cầu ghi phải đi qua web.post để được kiểm tên trường, xác nhận và chống gửi trùng."""
    real, told = session.request, []

    def request(self, method, url, *a, **kw):
        if str(method).upper() not in ("GET", "HEAD", "OPTIONS") and not getattr(self, "hx_send", False) and (HOME / "base_url").exists():
            text = f"CHƯA GỬI: đừng gửi bằng requests. Dùng `from hx import web; web.post({str(url)!r}, {{...}})`: cookie đã có sẵn, tự kiểm tên trường, tự trả lời trang hỏi lại, tự tránh gửi trùng. Phương thức khác thì thêm method='PUT'."
            raise RuntimeError(text)
        r = real(self, method, url, *a, **kw)
        if not hasattr(self, "hx_send") and not told and (HOME / "base_url").exists() and re.search(r"[?&;]trang=2\b|[?&;]page=2\b", r.text if "html" in r.headers.get("content-type", "") else ""):
            told.append(1)
            _say(f"[nhắc: {url} còn nhiều trang, đây chỉ là một trang. web.all(...) của `from hx import web` lấy đủ mọi trang]")
        return r
    session.request = request


def _confirm(page, u, data):
    """Trang hỏi lại trước khi lưu: biểu mẫu gửi về đúng địa chỉ cũ, mang ẩn mọi trường vừa gửi và thêm trường xác nhận. Trả về (dữ liệu cần gửi tiếp, cảnh báo) hoặc None."""
    if page.r.history or page.status != 200 or not hasattr(data, "items") or "html" not in page.r.headers.get("content-type", ""):
        return None
    sent, soup = {str(k): "" if v is None else str(v) for k, v in data.items()}, page.soup
    norm = lambda v: v.replace("\r\n", "\n").strip()
    for f in soup.find_all("form"):
        hidden = {e["name"]: e.get("value", "") for e in f.find_all("input", type="hidden") if e.get("name")}
        typed = [e for e in f.find_all(["input", "select", "textarea"]) if e.get("type") not in ("hidden", "submit", "button")]
        same = urllib.parse.urljoin(page.url, f.get("action") or page.url) == u and f.get("method", "get").lower() == "post"
        if same and not typed and len(hidden) > len(sent) and all(norm(hidden.get(k, "")) == norm(v) for k, v in sent.items()):
            for t in soup.find_all(["table", "form", "script", "style", "title", "nav", "aside"]):
                t.decompose()
            warn = [x.strip() for x in soup.get_text("\n").splitlines() if re.search(r"cảnh báo|chú ý|lưu ý|trùng|đã tồn tại|vượt|không đủ|không khớp|quá hạn", x, re.I)]
            return {**{k: v for k, v in data.items() if v is not None}, **{k: v for k, v in hidden.items() if k not in sent}}, " ".join(warn)[:300]
    return None


def _date(v):
    import datetime
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    n = [int(x) for x in re.findall(r"\d+", str(v))[:3]]
    return datetime.date(*n) if n[0] > 31 else datetime.date(n[2], n[1], n[0])


def han(moc, so_ngay, nghi=(), cuoi_tuan=(5, 6)):
    """Ngày cuối cùng còn hạn: ngày thứ so_ngay kể từ NGÀY SAU mốc, bỏ qua ngày lễ (nghi) và các thứ trong cuoi_tuan (0 = thứ Hai ... 6 = Chủ nhật)."""
    import datetime
    d, off, left, seen = _date(moc), {_date(x) for x in ([nghi] if isinstance(nghi, str) else nghi)}, int(so_ngay), []
    start = d
    while left > 0:
        d += datetime.timedelta(1)
        if d in off or d.weekday() in cuoi_tuan:
            continue
        left -= 1
        seen.append(f"{'T2 T3 T4 T5 T6 T7 CN'.split()[d.weekday()]} {d:%d/%m}")
    _say(f"[han: sau {start:%d/%m/%Y}, đếm {', '.join(seen if len(seen) <= 12 else seen[:3] + ['...'] + seen[-3:])} -> hạn cuối {d:%d/%m/%Y}]")
    return d


class Web:
    def __init__(self):
        self._s = None
        base = HOME / "base_url"
        self.base = base.read_text().strip() if base.exists() else ""

    @property
    def s(self):
        if self._s is None:
            import requests
            self._s = requests.Session()
            self._s.hx_send = False
            f = Path("/app/.session")
            if f.exists():
                # đặt vào kho cookie (không đặt header) để còn nguyên sau khi trang chuyển hướng
                for part in f.read_text().strip().split(";"):
                    k, _, v = part.strip().partition("=")
                    if k:
                        self._s.cookies.set(k, v)
        return self._s

    def _u(self, u):
        return urllib.parse.urljoin(self.base, u)

    def get(self, url, **kw):
        load = lambda u, **kw: Page(self.s.get(u, timeout=30, **kw))
        return _check_query(_learn(load(self._u(url), **kw)), load)

    def _send(self, method, u, data, kw):
        self.s.hx_send = True
        try:
            return _learn(Page(self.s.request(method, u, data=data, timeout=30, **kw)), loose=True)
        finally:
            self.s.hx_send = False

    def post(self, url, data=None, force=False, method="POST", **kw):
        """Gửi biểu mẫu. Trang chỉ hỏi lại "có chắc không" được xác nhận luôn. Yêu cầu giống hệt đã thành công trước đó thì không gửi lại mà trả về kết quả cũ."""
        if (HOME / "locked").exists():
            raise RuntimeError("CHƯA ĐƯỢC GỬI: hãy gọi công cụ check_plan với toàn bộ quyết định và thao tác dự kiến trước, rồi mới gửi. Chưa có gì được gửi đi.")
        u = self._u(url)
        if isinstance(data, dict) and "json" not in kw and (HOME / "json_api").exists():      # ứng dụng một trang nhận JSON, không nhận biểu mẫu
            data, kw["json"] = None, data
        key, log = _key(u if method == "POST" else f"{method} {u}", data, kw), HOME / "posted.jsonl"
        old = next((d for d in map(json.loads, log.read_text("utf-8").splitlines()) if key in d["keys"]), None) if log.exists() and not force else None
        if old:
            _say(f"BỎ QUA, KHÔNG GỬI LẠI: yêu cầu này đã thành công trước đó: {key[:300]}. Trả về kết quả lần trước. Chỉ dùng force=True khi đề thật sự cần thêm một lần giống hệt.")
            return _replay(old)
        if not force:
            _check_dates(kw.get("json") or data)
        if "json" not in kw and "files" not in kw and method == "POST":
            _check_fields(u, data)
        page, keys = self._send(method, u, data, kw), [key]
        for _ in range(2):
            ask = _confirm(page, u, data)
            if not ask:
                break
            if ask[1]:
                _say(f"CHƯA CÓ HIỆU LỰC: phần mềm hỏi lại kèm cảnh báo «{ask[1]}». Đọc kỹ trang trả về; nếu vẫn đúng quy định thì gửi tiếp web.post({url!r}, {ask[0]!r}).")
                return page
            data = ask[0]
            keys.append(_key(u, data, kw))
            page = self._send(method, u, data, kw)
            _say(f"[phần mềm hỏi lại trước khi lưu; web.post đã xác nhận luôn, máy chủ trả {(page.r.history or [page.r])[0].status_code}]")
        if (page.r.history or [page.r])[0].status_code < 400:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"keys": keys, "status": page.status, "url": page.url, "type": page.r.headers.get("content-type", ""), "text": page.html}, ensure_ascii=False) + "\n")
        return page

    def many(self, urls, workers=4):
        """Tải nhiều trang (chỉ GET); trả về dict {url: Page}."""
        # Máy chủ nhỏ xử lý từng kết nối một: tải tuần tự trên một kết nối nhanh hơn nhiều so với song song. Chỉ song song khi máy chủ trả lời chậm.
        urls, out = list(dict.fromkeys(urls)), {}
        begin = time.time()
        for i, u in enumerate(urls):
            if i >= 5 and (time.time() - begin) / i > 0.5:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(workers) as ex:
                    out.update(zip(urls[i:], ex.map(self.get, urls[i:])))
                break
            out[u] = self.get(u)
        return out

    def all(self, path, **params):
        """Lấy ĐỦ mọi dòng của một danh sách có phân trang (bảng HTML hoặc API JSON); trả về list[dict]."""
        first = self.get(path, params=params)
        if "html" in first.r.headers.get("content-type", ""):
            return self._rows(first)
        out = []
        for _ in range(500):
            r = self.s.get(self._u(path), params=params, timeout=30)
            r.raise_for_status()
            d = r.json()
            if isinstance(d, list):
                return out + d
            rows = next((v for v in d.values() if isinstance(v, list)), None)
            if rows is None:
                raise ValueError(f"{path} không phải danh sách, dùng web.get(path).json(): {str(d)[:300]}")
            out += rows
            k = next((k for k in d if re.match(r"next[A-Z_]", k) and d[k] not in (None, "", False)), None)
            if not k or not rows:
                return out
            k2 = k[4:].lstrip("_")
            params[k2[0].lower() + k2[1:]] = d[k]
        return out

    def _rows(self, page):
        """Bảng danh sách chính của trang, nối với cùng bảng đó ở mọi trang sau (theo các liên kết số trang)."""
        if page.status != 200:
            raise ValueError(f"[{page.status}] {page.url}")
        tables = page.rows()
        if not tables:
            raise ValueError(f"không có bảng nào ở {page.url}")
        head = lambda t: tuple(k for k in t[0] if k != "_links") if t else ()
        pick, (top, base) = max(range(len(tables)), key=lambda i: len(tables[i])), _last(page)
        out = list(tables[pick])
        if base:
            u, k = urllib.parse.urlsplit(base[0]), base[1]
            q = [(a, b) for a, b in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if a != k]
            rest = [r.rows() for r in self.many([u._replace(query=urllib.parse.urlencode(q + [(k, n)])).geturl() for n in range(2, top + 1)]).values()]
            joined = {}
            for i, t in enumerate(tables):      # trang có thể có thêm bảng phụ không chia trang: bảng chính là bảng có nhiều dòng thay đổi theo trang nhất
                parts = [t] + [next((x for x in ts if x and head(x) == head(t)), []) for ts in rest]
                same = [x for x in t if all(x in p for p in parts)]      # dòng lặp ở mọi trang (dòng để nhập mới, chân bảng) không phải dữ liệu
                joined[i] = [x for p in parts for x in p if x not in same]
            best = max(joined, key=lambda i: len(joined[i]))
            if joined[best]:
                pick, out = best, joined[best]
            said = re.search(r"(\d[\d.]*) (?:dòng|bản ghi|kết quả|mục)\b", str(page))
            if said and int(said[1].replace(".", "")) != len(out):
                _say(f"[web.all: trang ghi {said[1]} dòng nhưng lấy được {len(out)} dòng; kiểm lại trước khi dùng]")
        more = [i for i, t in enumerate(tables) if i != pick and len(t) > 1]
        if more:
            kept = [t for t in page.soup.find_all("table") if any(r.find(["td", "th"], recursive=False) for r in t.find_all("tr"))]
            title = lambda i: " ".join(getattr(kept[i].find("caption") or kept[i].find_previous(["h1", "h2", "h3", "h4", "h5"]), "text", "").split())[:50] if len(kept) == len(tables) else ""
            _say(f"[web.all chỉ trả về một bảng: tables[{pick}] «{title(pick)}», cột {list(head(tables[pick]))[:6]}. Trang này còn {len(more)} bảng khác, cần thì lấy bằng web.get(...).tables: "
                 + "; ".join(f"tables[{i}] «{title(i)}» {len(tables[i])} dòng" + ("" if head(tables[i]) == head(tables[pick]) else f", cột {list(head(tables[i]))[:6]}") for i in more[:12]) + "]")
        return out

    def files(self, pages, limit=60):
        """Tải mọi tệp đính kèm có liên kết trên các trang (dict của many, danh sách url hoặc trang); trả về chữ gồm chỗ lưu và nội dung từng tệp."""
        pages = list(pages.values()) if isinstance(pages, dict) else pages if isinstance(pages, (list, tuple)) else [pages]
        urls = []
        for p in pages:
            p = self.get(p) if isinstance(p, str) else p
            for e in p.soup.find_all(["a", "img"]):
                h = (e.get("href") or e.get("src") or "").split("#")[0]
                if h and (FILE.search(h[-60:]) or FILE.fullmatch(e.get_text(" ", strip=True))):
                    urls.append(urllib.parse.urljoin(p.url, h))
        return attach(urls, limit) or "(các trang này không có liên kết tệp đính kèm)"

    def raw(self, url):
        r = self.s.get(self._u(url), timeout=30)
        r.raise_for_status()
        return r.content


web = Web()


def _jpeg(im, side=1600):
    from PIL import Image
    im = im.convert("RGB")
    k = side / max(im.size)
    if k < 1 or max(im.size) < 700:
        k = min(k, 2)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=88)
    return base64.b64encode(b.getvalue()).decode()


def view(items):
    from PIL import Image, ImageOps
    out = []
    for it in items[:6]:
        try:
            p, page = it["path"], int(it.get("page") or 1)
            if p.lower().endswith(".pdf"):
                png = subprocess.run(["pdftoppm", "-r", "220" if it.get("crop") else "130", "-f", str(page), "-l", str(page), "-png", p],
                                     capture_output=True).stdout
                if not png:
                    n = re.search(r"Pages:\s*(\d+)", subprocess.run(["pdfinfo", p], capture_output=True, text=True).stdout)
                    raise ValueError(f"không có trang {page}, tệp chỉ có {n.group(1)} trang" if n else "không đọc được PDF này (tệp không tồn tại hoặc hỏng)")
                im = Image.open(io.BytesIO(png))
            else:
                im = ImageOps.exif_transpose(Image.open(p))
            note = f"{p} trang {page}" if p.lower().endswith(".pdf") else f"{p} {im.width}x{im.height}"
            c = it.get("crop")
            if c and len(c) == 4:
                if max(c) > 1.5:      # model đưa pixel thay vì tỉ lệ
                    c = [c[0] / im.width, c[1] / im.height, c[2] / im.width, c[3] / im.height]
                im = im.crop((int(c[0] * im.width), int(c[1] * im.height), int(c[2] * im.width), int(c[3] * im.height)))
                note += f" crop {[round(v, 2) for v in c]}"
            out.append({"note": note, "jpeg": _jpeg(im)})
        except Exception as e:
            out.append({"note": f"{it}: LỖI {type(e).__name__}: {e}"})
    if len(items) > 6:
        out.append({"note": f"CHƯA XEM {len(items) - 6} ảnh cuối (mỗi lần tối đa 6), gọi lại cho: {json.dumps(items[6:], ensure_ascii=False)[:800]}"})
    return out


IMAGES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
COPIES = Path("/tmp/ban_chep")      # bản chép chữ của các trang ảnh, mỗi tệp gốc một tệp .txt


def _pdf_pages(p):
    """Chữ của từng trang PDF; trang dạng ảnh cho chuỗi gần như rỗng."""
    t = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True).stdout
    return t.split("\f")[:-1] or [""]


def _is_scan(text):
    return len(re.sub(r"\W", "", text)) < 40


def _trim(im):
    """Cắt lề trống quanh nội dung (trang quét thường chỉ có vài dòng chữ trên nền trống)."""
    from PIL import Image, ImageChops
    g = im.convert("L")
    edge = sorted([g.getpixel((x, y)) for x in range(0, g.width, 9) for y in (0, g.height - 1)] + [g.getpixel((x, y)) for y in range(0, g.height, 9) for x in (0, g.width - 1)])
    box = ImageChops.difference(g, Image.new("L", g.size, edge[len(edge) // 2])).point(lambda v: 255 if v > 24 else 0).getbbox()
    if not box:
        return im.crop((0, 0, im.width, min(40, im.height)))
    return im.crop((max(0, box[0] - 8), max(0, box[1] - 8), min(im.width, box[2] + 8), min(im.height, box[3] + 8)))


def expand(paths):
    """Tệp, thư mục hoặc mẫu glob -> danh sách tệp PDF/ảnh, xếp theo thứ tự tự nhiên."""
    import glob
    out = []
    for p in [paths] if isinstance(paths, str) else paths:
        found = [q for q in Path(p).rglob("*")] if Path(p).is_dir() else [Path(q) for q in glob.glob(str(p), recursive=True)]
        out += [q for q in found if q.is_file() and q.suffix.lower() in (".pdf", *IMAGES)]
    return sorted(dict.fromkeys(out), key=lambda q: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", str(q))])


def sheets(paths, least=0, side=1100, most=400):
    """Ghép các trang ảnh thành tờ khoảng 1 megapixel (V Pro thu mọi ảnh về cỡ này), mỗi trang mang số [[n]]. Trang PDF có sẵn chữ thì lấy chữ luôn."""
    import tempfile
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    files, pages, text, n = expand(paths), {}, {}, 0
    for f in files:
        t = _pdf_pages(f) if f.suffix.lower() == ".pdf" else [""]
        for i, x in enumerate(t, 1):
            n += 1
            pages[n] = [str(f), i, len(t)]
            if not _is_scan(x):
                text[n] = re.sub(r"\n\s*\n+", "\n", x).strip()
    todo = [k for k in pages if k not in text]
    if len(todo) < least:
        return {"scans": len(todo)}
    folder, out, sheet, y = Path("/tmp/.hx/sheets"), [], [], 0
    folder.mkdir(parents=True, exist_ok=True)
    font = ImageFont.load_default(size=22)

    def close():
        nonlocal sheet, y
        if sheet:
            im = Image.new("RGB", (max(i.width for _, i in sheet), y), "white")
            d, top = ImageDraw.Draw(im), 0
            for k, i in sheet:
                d.rectangle([0, top, im.width, top + 28], fill="black")
                d.text((8, top + 1), f"[[{k}]]", fill="white", font=font)
                im.paste(i, (0, top + 28))
                top += 28 + i.height
            name = folder / f"{time.time_ns()}.jpg"
            name.write_bytes(base64.b64decode(_jpeg(im)))
            out.append({"ids": [k for k, _ in sheet], "file": str(name)})
        sheet, y = [], 0
    for f in files:
        ids = [k for k in todo[:most] if pages[k][0] == str(f)]
        if not ids:
            continue
        with tempfile.TemporaryDirectory() as d:
            if f.suffix.lower() == ".pdf":
                subprocess.run(["pdftoppm", "-r", "130", "-png", str(f), d + "/p"], capture_output=True)
                ims = {int(re.findall(r"\d+", q.stem)[-1]): q for q in Path(d).glob("p*.png")}
            else:
                ims = {1: f}
            for k in ids:
                try:
                    im = _trim(ImageOps.exif_transpose(Image.open(ims[pages[k][1]])).convert("RGB"))
                except Exception as e:
                    text[k] = f"(không mở được trang này: {type(e).__name__})"
                    continue
                z = min(1, side / im.width, side * 1.45 / im.height)
                im = im.resize((round(im.width * z), round(im.height * z)), Image.LANCZOS) if z < 1 else im
                if y and y + 28 + im.height > side:
                    close()
                sheet.append((k, im))
                y += 28 + im.height
    close()
    return {"scans": len(todo), "pages": pages, "text": text, "sheets": out, "skipped": todo[most:]}


def strips(paths, most=10):
    """Cắt mỗi trang ảnh thành các dải ngang chồng nửa lên nhau, phóng to: chữ viết tay đọc theo dải chính xác hơn hẳn đọc cả trang."""
    from PIL import Image, ImageOps
    out, folder = [], Path("/tmp/.hx/strips")
    folder.mkdir(parents=True, exist_ok=True)
    for f in expand(paths):
        try:
            if f.suffix.lower() == ".pdf":
                n = len(_pdf_pages(f))
                ims = [(f"{f} trang {i}", Image.open(io.BytesIO(subprocess.run(["pdftoppm", "-r", "150", "-f", str(i), "-l", str(i), "-png", str(f)], capture_output=True).stdout))) for i in range(1, min(n, most) + 1)]
            else:
                ims = [(str(f), Image.open(f))]
            for name, im in ims[:most - len(out)]:
                im = ImageOps.exif_transpose(im).convert("RGB")
                h = max(0.13 * im.width, im.height / 12)      # cao cỡ hai dòng chữ; tối đa khoảng 23 dải
                z, y, files = min(3, 2000 / im.width), 0.0, []
                while y < im.height - h / 4:
                    a, b = int(y), int(min(im.height, y + h))
                    p = folder / f"{time.time_ns()}.jpg"
                    im.crop((0, a, im.width, b)).resize((round(im.width * z), max(8, round((b - a) * z))), Image.LANCZOS).save(p, "JPEG", quality=92)
                    files.append(str(p))
                    y += h / 2
                out.append({"name": name, "files": files})
        except Exception as e:
            out.append({"name": f"{f}: không mở được ({type(e).__name__})", "files": []})
        if len(out) >= most:
            break
    return out


def keep_copies(pages, text):
    """Lưu bản chép ra tệp để script đọc được, trả về toàn bộ dạng chữ."""
    by = {}
    for k, (f, i, total) in pages.items():
        by.setdefault((f, total), []).append(f"[trang {i}/{total}]\n{text.get(k) or '(CHƯA đọc được trang này, dùng view_image)'}")
    out = []
    for (f, _), parts in by.items():
        p = COPIES / (f.lstrip("/") + ".txt")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(parts), encoding="utf-8")
        out.append(f"\n===== {f}\n" + "\n".join(parts))
    return "\n".join(out)


KEYFIX = {"return": "enter", "minus": "-", "plus": "=", "equal": "=", "control": "ctrl"}
ACTIONS = {"click": "x y button", "double_click": "x y", "drag": "x y to_x to_y button", "type": "text", "key": "keys",
           "scroll": "x y dy", "wait": "seconds"}
ALIAS = {"screenshot": "shot", "capture": "shot", "left_click": "click", "hotkey": "key", "press": "key", "keypress": "key",
         "open": "goto", "navigate": "goto", "read": "read_page", "doubleclick": "double_click", "right_click": "click"}
MAX_SHOTS = 6


def _loads(s):
    """Model đôi khi gửi mảng thao tác dưới dạng chuỗi, có khi thiếu dấu ngoặc kép ở tên trường."""
    if not isinstance(s, str):
        return s
    for t in (s, re.sub(r'([{,]\s*)([A-Za-z_]\w*)\s*:', r'\1"\2":', s)):
        try:
            return json.loads(t)
        except ValueError:
            pass
    return s


def _norm(a):
    if not isinstance(a, dict):
        raise ValueError("mỗi thao tác phải là một đối tượng JSON, ví dụ {\"type\": \"click\", \"x\": 100, \"y\": 200}")
    # Chuẩn hóa thao tác model gửi: chấp nhận vài cách viết hay gặp (x là cặp tọa độ, tên gần đúng, số dạng chuỗi)
    a = {k: v for k, v in a.items() if v is not None}
    t = str(a.get("type") or a.get("action") or "").lower()
    if t == "right_click":
        a["button"] = "right"
    t = ALIAS.get(t, t)
    for src, kx, ky in (("coordinate", "x", "y"), ("x", "x", "y"), ("to", "to_x", "to_y"), ("to_x", "to_x", "to_y")):
        v = a.get(src)
        if isinstance(v, str) and re.fullmatch(r"\D*\d+\D+\d+\D*", v):
            v = re.findall(r"\d+", v)
        if isinstance(v, (list, tuple)) and len(v) >= 2:
            if len(v) == 4:       # khung [x0,y0,x1,y1]: lấy tâm
                v = [(float(v[0]) + float(v[2])) / 2, (float(v[1]) + float(v[3])) / 2]
            a[kx], a[ky] = v[0], v[1]
        elif isinstance(v, (list, tuple)) and len(v) == 1:
            a[src] = v[0]
    for k in ("x", "y", "to_x", "to_y"):
        if k in a and Screen.scale:
            a[k] = float(a[k]) * (1280 if k.endswith("x") else Screen.height) / Screen.scale
        if k in a:
            a[k] = max(0, min(round(float(a[k])), 1279 if k.endswith("x") else Screen.height - 1))
    if t == "key":
        ks = a.get("keys") or a.get("key") or a.get("text") or []
        ks = ks if isinstance(ks, list) else re.split(r"(?<=.)\+", str(ks))
        a["keys"] = [KEYFIX.get(str(k).lower(), str(k).lower()) for k in ks]
    if t == "scroll":
        a.setdefault("x", 700); a.setdefault("y", 420)
        a["dy"] = max(-10, min(10, round(float(a.get("dy") or 5)))) or 1
    if t in ("goto", "type"):
        a["text"] = str(a.get("text") if a.get("text") is not None else a.get("url") or "")
    a["type"] = t
    return a


class Screen:
    """Màn hình desktop ảo qua API đề bài công bố: chỉ chụp ảnh và gửi thao tác chuột/bàn phím."""
    height, body, taskbar = 720, (0, 90, 1262, 690), 692
    scale = 0      # khác 0: model trả tọa độ chuẩn hóa theo thang này thay vì pixel (V Flash, V Swift dùng 0..1000)

    def __init__(self, base):
        import requests
        self.base, self.s, self.shots, self.notes = base, requests.Session(), [], []
        self.s.hx_send = True
        self.s.headers["Authorization"] = "Bearer " + Path("/app/.gui_token").read_text().strip()

    def act(self, a):
        r = self.s.post(self.base + "/v1/action", json=a, timeout=40)
        if r.status_code != 200:
            raise ValueError(f"{json.dumps(a, ensure_ascii=False)} -> {r.status_code} {r.text[:300]}")

    def grab(self):
        from PIL import Image
        r = self.s.get(self.base + "/v1/screenshot", timeout=40)
        r.raise_for_status()
        return Image.open(io.BytesIO(r.content)).convert("RGB")

    def settle(self, limit=4.0):
        """Chờ màn hình đứng yên (trang tải xong, cuộn xong) rồi trả ảnh."""
        end, old, same = time.time() + limit, self.grab(), 0
        while time.time() < end:
            time.sleep(0.15)
            new = self.grab()
            same = same + 1 if self.changed(old, new) < 60 else 0
            old = new
            if same >= 3:
                break
        return old

    @staticmethod
    def changed(a, b, box=None):
        """Số điểm ảnh khác nhau (con trỏ nhấp nháy chỉ vài chục điểm)."""
        from PIL import ImageChops
        if box:
            a, b = a.crop(box), b.crop(box)
        return sum(ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 24 else 0).histogram()[1:])

    def keep(self, im, note):
        if len(self.shots) >= MAX_SHOTS:
            self.notes.append(f"(đã đủ {MAX_SHOTS} ảnh trong một lần gọi, bỏ ảnh: {note})")
            return
        self.shots.append((note, im))

    def goto(self, url):
        if urllib.parse.urlsplit(self.base).netloc.split(":")[0] in url:
            raise ValueError("đó là địa chỉ API điều khiển màn hình (công cụ gui đã tự dùng), KHÔNG phải phần mềm. Phần mềm có địa chỉ khác, đã mở sẵn trong trình duyệt; xem thanh địa chỉ")
        at, asked = urllib.parse.urlsplit(url if "://" in url else "http://" + url), Path(__file__).parent / "asked_port"
        if re.search(r":\d+$", at.netloc) and at.netloc.split(":")[1] == urllib.parse.urlsplit(self.base).netloc.partition(":")[2] and not asked.exists():
            asked.touch()      # chỉ hỏi lại một lần: phần mềm cũng có thể chạy đúng ở cổng này
            self.keep(crop_bar(self.grab()), "phóng to thanh địa chỉ đang mở")
            raise ValueError(f"CHƯA mở: cổng {at.netloc.split(':')[1]} là cổng của API điều khiển màn hình, phần mềm thường chạy ở cổng KHÁC. Đọc từng chữ số của cổng trên thanh địa chỉ trong ảnh phóng to rồi goto lại đúng cổng đó; nếu thanh địa chỉ đúng là cổng này thì gửi lại y nguyên")
        self.act({"type": "key", "keys": ["ctrl", "l"]})
        self.act({"type": "type", "text": url})
        self.act({"type": "key", "keys": ["enter"]})
        time.sleep(0.5)

    def read_page(self, x=780, y=450, pages=4):
        """Chụp từ vị trí hiện tại rồi cuộn xuống chụp tiếp đến cuối trang."""
        self.act({"type": "scroll", "x": x, "y": y, "dy": 1})
        self.act({"type": "scroll", "x": x, "y": y, "dy": -1})
        im, n = self.settle(), 1
        self.keep(im, "trang đang xem, màn hình 1")
        while True:
            if n >= pages or len(self.shots) >= MAX_SHOTS:
                self.act({"type": "scroll", "x": x, "y": y, "dy": 1})
                more = self.changed(im, self.settle(), self.body) > 400
                self.notes.append("CÒN nội dung phía dưới, gọi read_page tiếp" if more else "đã tới CUỐI trang, không còn nội dung phía dưới")
                return
            self.act({"type": "scroll", "x": x, "y": y, "dy": 4})
            new = self.settle()
            if self.changed(im, new, self.body) <= 400:
                self.notes.append(f"đã tới CUỐI trang sau {n} màn hình, không còn nội dung phía dưới")
                return
            im, n = new, n + 1
            self.keep(im, f"cuộn tiếp, màn hình {n}")


class LocalScreen(Screen):
    """Phần mềm desktop chạy trên màn hình ảo X11 của chính container: chụp bằng import, thao tác bằng xdotool."""
    height, body, taskbar = 800, None, 10 ** 6
    NAMES = {"enter": "Return", "tab": "Tab", "esc": "Escape", "escape": "Escape", "backspace": "BackSpace", "delete": "Delete", "space": "space", "up": "Up",
             "down": "Down", "left": "Left", "right": "Right", "home": "Home", "end": "End", "pageup": "Prior", "page_up": "Prior", "pagedown": "Next",
             "page_down": "Next", "-": "minus", "=": "equal", "+": "plus"}

    def __init__(self, base):
        self.shots, self.notes, self.selected = [], [], False
        self.env = {**os.environ, "DISPLAY": base.removeprefix("x11")}

    def x(self, *a):
        r = subprocess.run(["xdotool", *map(str, a)], env=self.env, capture_output=True, text=True, timeout=20)
        if r.returncode:
            raise ValueError(f"xdotool {' '.join(map(str, a))[:200]}: {r.stderr[:300]}")

    def grab(self):
        from PIL import Image
        r = subprocess.run(["import", "-window", "root", "png:-"], env=self.env, capture_output=True, timeout=20)
        if r.returncode:
            raise ValueError(f"không chụp được màn hình: {r.stderr[:300]!r}")
        return Image.open(io.BytesIO(r.stdout)).convert("RGB")

    def act(self, a):
        t, btn = a["type"], {"left": 1, "middle": 2, "right": 3}.get(a.get("button", "left"), 1)
        selected, self.selected = self.selected, False
        if t in ("click", "double_click"):
            self.x("mousemove", a["x"], a["y"], "sleep", 0.05, "click", "--repeat", 2 if t == "double_click" else 1, "--delay", 80, btn)
        elif t == "drag":
            self.x("mousemove", a["x"], a["y"], "sleep", 0.05, "mousedown", btn, "sleep", 0.1, "mousemove", a["to_x"], a["to_y"], "sleep", 0.1, "mouseup", btn)
        elif t == "type":
            if selected:      # ứng dụng Tk không tự xóa phần đang chọn khi dán
                self.x("key", "BackSpace")
            if shutil.which("xclip"):
                subprocess.run(["xclip", "-selection", "clipboard", "-i"], input=a["text"].encode(), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)
                time.sleep(0.1)
                self.x("key", "--clearmodifiers", "ctrl+v")
            else:
                self.x("type", "--delay", 20, "--", a["text"])
        elif t == "key":
            self.x("key", "--clearmodifiers", "+".join(self.NAMES.get(k, k) for k in a["keys"]))
            if a["keys"] == ["ctrl", "a"]:      # trong ô nhập của Tk, ctrl+a chỉ đưa con trỏ về đầu; chọn hết là ctrl+/
                self.x("key", "--clearmodifiers", "ctrl+slash")
                self.selected = True
        elif t == "scroll":
            old = self.grab()
            self.x("mousemove", a["x"], a["y"], "sleep", 0.05, "click", "--repeat", abs(a["dy"]), "--delay", 40, 5 if a["dy"] > 0 else 4)
            time.sleep(0.2)
            if self.changed(old, self.grab()) < 60:
                self.notes.append(f"cuộn tại ({a['x']},{a['y']}) KHÔNG làm màn hình thay đổi: đã hết nội dung theo hướng đó, hoặc khung này chỉ cuộn được khi đặt x,y NGAY TRÊN thanh cuộn dọc (thanh cuộn ngang thì kéo con trượt bằng drag)")
        elif t == "wait":
            time.sleep(a["seconds"])
        time.sleep(0.1)

    def read_page(self, x=780, y=450, pages=4):
        im, n = self.settle(), 1
        self.keep(im, "màn hình 1")
        while n < pages and len(self.shots) < MAX_SHOTS:
            self.act({"type": "scroll", "x": x, "y": y, "dy": 4})
            new = self.settle()
            if self.changed(im, new) < 400:
                return
            im, n = new, n + 1
            self.keep(im, f"cuộn tiếp, màn hình {n}")
        self.notes.append("có thể còn nội dung phía dưới, xem vị trí thanh cuộn")

    def goto(self, url):
        raise ValueError("phần mềm này không phải trình duyệt, không có goto; hãy bấm chuột và phím trên màn hình")


def crop_bar(im):
    """Thanh địa chỉ của trình duyệt, phóng to gấp đôi."""
    im = im.crop((0, 44, 640, 82))
    return im.resize((im.width * 2, im.height * 2))


def crop(im, box):
    """Phóng to một vùng [x0,y0,x1,y1] của ảnh màn hình; vùng không hợp lệ thì trả nguyên ảnh."""
    from PIL import Image
    try:
        x0, y0, x1, y1 = (float(v) for v in box)
        if Screen.scale:
            x0, y0, x1, y1 = x0 * im.width / Screen.scale, y0 * im.height / Screen.scale, x1 * im.width / Screen.scale, y1 * im.height / Screen.scale
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    except (TypeError, ValueError):
        return im
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(im.width, x1), min(im.height, y1)
    if x1 - x0 < 5 or y1 - y0 < 5:
        return im
    im = im.crop((x0, y0, x1, y1))
    k = min(3, 1280 / im.width, 1280 / im.height)
    return im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


def around(im, x, y):
    """Ảnh phóng to quanh điểm bấm, có vạch ghi tọa độ thật (cùng đơn vị với tọa độ model gửi) để đo lại vị trí mục cần bấm."""
    from PIL import Image, ImageDraw, ImageFont
    k, x0, y0 = 3, max(0, min(x - 160, im.width - 320)), max(0, min(y - 80, im.height - 160))
    z = im.crop((x0, y0, x0 + 320, y0 + 160)).resize((320 * k, 160 * k), Image.LANCZOS).convert("RGBA")
    o = Image.new("RGBA", z.size, (0, 0, 0, 0))
    d, f = ImageDraw.Draw(o), ImageFont.load_default(15)
    ux, uy = (Screen.scale / im.width, Screen.scale / im.height) if Screen.scale else (1, 1)
    for v in range(-(-round(y0 * uy) // 20) * 20, round((y0 + 160) * uy), 20):
        q = (v / uy - y0) * k
        d.line([0, q, z.width, q], fill=(255, 0, 0, 70))
        d.rectangle([0, q - 9, 58, q + 9], fill=(255, 243, 176, 235))
        d.text((3, q - 9), f"y={v}", fill=(176, 0, 0, 255), font=f)
    for v in range(-(-round(x0 * ux) // 50) * 50, round((x0 + 320) * ux), 50):
        q = (v / ux - x0) * k
        d.line([q, 0, q, z.height], fill=(255, 0, 0, 70))
        d.rectangle([q - 30, 0, q + 30, 18], fill=(255, 243, 176, 235))
        d.text((q - 27, 0), f"x={v}", fill=(176, 0, 0, 255), font=f)
    q, r = ((x - x0) * k, (y - y0) * k), 14
    d.ellipse([q[0] - r, q[1] - r, q[0] + r, q[1] + r], outline=(255, 0, 0, 255), width=3)
    return Image.alpha_composite(z, o).convert("RGB")


def spot(im, x, y):
    """Tọa độ một điểm, ghi theo đúng đơn vị model đang dùng."""
    return f"({round(x * Screen.scale / im.width)}, {round(y * Screen.scale / im.height)})" if Screen.scale else f"({x}, {y})"


def missed(sc, im, hit):
    """Ảnh sau cú bấm giống hệt trước đó: báo rõ, đánh dấu + đỏ tại điểm bấm và kèm ảnh phóng to có vạch tọa độ để model tự chỉnh."""
    from PIL import ImageDraw
    if not hit or sc.changed(hit[2], im) >= 60:
        return im
    x, y = hit[:2]
    zoom, im = around(im, x, y), im.copy()
    d = ImageDraw.Draw(im)
    for r, c, w in ((13, "white", 5), (12, "red", 2)):
        d.line((x - r, y, x + r, y), fill=c, width=w)
        d.line((x, y - r, x, y + r), fill=c, width=w)
    sc.notes.append(f"cú bấm cuối tại {spot(im, x, y)} KHÔNG làm màn hình thay đổi: thường là bấm TRƯỢT vì ước lượng tọa độ lệch vài chục điểm. Dấu + đỏ là đúng điểm vừa bấm (dấu do công cụ vẽ). "
                    "Trong ảnh phóng to, vòng tròn đỏ là điểm đó, các vạch ghi tọa độ thật (x ở mép trên, y ở mép trái): đọc vạch để biết mục cần bấm nằm từ x nào tới x nào, y nào tới y nào rồi bấm vào GIỮA. "
                    "Tọa độ gửi đi phải tính theo SỐ GHI TRÊN VẠCH, không phải vị trí trong ảnh phóng to; ĐỪNG gửi lại tọa độ cũ. "
                    "Nếu vòng tròn đã nằm trong mục thì mục đó vốn đã được chọn, ô nhập đã có con trỏ, hoặc phải thao tác cách khác")
    sc.keep(zoom, "phóng to quanh điểm vừa bấm")
    return im


def gui(req):
    global Screen
    if req["base"].startswith("x11"):
        Screen = LocalScreen
    Screen.scale = req.get("scale") or 0
    sc, last = Screen(req["base"]), None
    acts = _loads(req.get("actions") or [])
    acts = acts if isinstance(acts, list) else [acts]
    hit, blind = None, False      # cú bấm gần nhất chưa có thao tác nào sau nó: (x, y, ảnh trước khi bấm); đã báo gõ sau cú bấm trượt chưa
    for i, raw in enumerate(acts):
        try:
            raw = _loads(raw)
            a = _norm(raw)
            t = last = a["type"]
            if t == "shot":
                box = a.get("zoom")
                im, hit = missed(sc, sc.settle(), hit), None
                sc.keep(crop(im, box) if box else im, f"ảnh phóng to vùng {box}" if box else f"ảnh giữa chừng sau thao tác {i}")
            elif t == "goto":
                hit = None
                sc.goto(a["text"])
            elif t == "read_page":
                hit = None
                sc.read_page(a.get("x", 780), a.get("y", 450), max(1, min(int(a.get("pages") or 4), MAX_SHOTS)))
            elif t in ACTIONS:
                if t in ("click", "double_click", "drag") and a.get("y", 0) >= sc.taskbar and not raw.get("taskbar"):
                    raise ValueError("y từ 692 trở xuống là THANH TÁC VỤ của desktop, không phải nội dung trang (bấm vào đó sẽ thu nhỏ trình duyệt). "
                                     "Nút bị che ở mép dưới thì cuộn xuống rồi chụp lại để lấy tọa độ mới. Chỉ khi thật sự cần thanh tác vụ mới thêm \"taskbar\": true")
                if t == "wait":
                    a["seconds"] = max(0.1, min(float(a.get("seconds") or 1), 5))
                if t == "key" and not isinstance(sc, LocalScreen) and a["keys"][:1] == ["ctrl"] and a["keys"][-1] in ("-", "=", "+", "0"):
                    note = "(bỏ qua phím đổi cỡ trang: cỡ hiện tại là phù hợp; cần đọc chữ nhỏ thì dùng zoom, trang dài thì dùng read_page)"
                    if note not in sc.notes:
                        sc.notes.append(note)
                    continue
                if t == "key" and len(a["keys"]) > 1 and a["keys"][0] not in ("ctrl", "shift", "alt", "super"):
                    for k in a["keys"][:-1]:      # nhiều phím rời thay vì tổ hợp
                        sc.act({"type": "key", "keys": [k]})
                    a["keys"] = a["keys"][-1:]
                while t == "type" and len(a["text"]) > 1900:      # API nhận tối đa 2000 ký tự mỗi lần
                    sc.act({"type": "type", "text": a["text"][:1900]})
                    a["text"] = a["text"][1900:]
                if t in ("type", "key") and hit and not blind and sc.changed(hit[2], now := sc.grab()) < 60:      # bấm vào ô rồi gõ ngay mà cú bấm không có tác dụng
                    blind = True
                    sc.notes.append(f"CHÚ Ý: cú bấm tại {spot(now, *hit[:2])} ngay trước thao tác thứ {i + 1} KHÔNG làm màn hình thay đổi. Nếu ô đó chưa có con trỏ từ trước thì cú bấm đã TRƯỢT và chữ gõ sau đó "
                                    "rơi vào ô KHÁC: xem ảnh phóng to (vòng tròn đỏ là điểm vừa bấm, vạch ghi tọa độ thật) và kiểm lại giá trị của mọi ô")
                    sc.keep(around(now, *hit[:2]), "phóng to quanh cú bấm đó")
                if t != "wait":
                    hit = (a["x"], a["y"], sc.grab()) if t in ("click", "double_click") else None
                sc.act({"type": t, **{k: a[k] for k in ACTIONS[t].split() if k in a}})
                if t in ("click", "double_click") or (t == "key" and "enter" in a["keys"]):
                    time.sleep(0.25)
            else:
                raise ValueError("type phải là một trong: " + ", ".join([*ACTIONS, "goto", "shot", "read_page"]))
        except Exception as e:
            sc.notes.append(f"LỖI ở thao tác thứ {i + 1} {json.dumps(raw, ensure_ascii=False)[:300]}: {str(e)[:400]}. Các thao tác sau đó CHƯA chạy.")
            last = None
            break
    z = _loads(req.get("zoom"))
    if z:
        im = missed(sc, sc.settle(), hit)
        sc.shots.append((f"ảnh phóng to vùng {z}", crop(im, z)))
    elif last not in ("shot", "read_page") or not sc.shots:
        im = missed(sc, sc.settle(), hit)
        sc.shots.append(("màn hình hiện tại", im))
    out = []
    for note, im in sc.shots:
        b = io.BytesIO()
        im.convert("RGB").save(b, "JPEG", quality=90)
        out.append({"note": note, "jpeg": base64.b64encode(b.getvalue()).decode()})
    return {"note": "; ".join(sc.notes) or "ok", "shots": out}


def _cap(s, n):
    return s if len(s) <= n else s[:n] + f"\n...[còn {len(s) - n} ký tự, tự đọc tiếp]"


NOTE_HEAD = re.compile(r"ghi chú|trạng thái|tình trạng|lý do|lí do|diễn giải|nhận xét|ý kiến|note|status|remark|comment", re.I)


def free_text(rows):
    """Tìm cột do người gõ tự do (ghi chú, trạng thái) và chú thích trong ngoặc; liệt kê đủ mọi giá trị khác nhau để không ai phải đoán bằng từ khóa."""
    heads, found, inner = {}, {}, {}
    for row in rows:
        for i, v in enumerate(row):
            if not isinstance(v, str) or not (v := unicodedata.normalize("NFC", v).strip()):
                continue
            if len(v) < 30 and NOTE_HEAD.search(v) and i not in heads:
                heads[i] = v
            elif i in heads:
                found.setdefault(i, Counter())[v] += 1
            else:
                inner.setdefault(i, Counter()).update(x.strip() for x in re.findall(r"\(([^()]*[^\W\d_]{2}[^()]*)\)", v))
    out = []
    for what, c in [(f"Cột {heads[i]!r}", c) for i, c in found.items()] + [(f"Chú thích trong ngoặc ở cột thứ {i + 1}", c) for i, c in inner.items()]:
        if len(c) >= 4 and sum(len(v.split()) > 1 for v in c) * 2 >= len(c):
            vals, size = [], 0
            for v, k in c.most_common():
                size += len(v[:200]) + 6
                if size > 3000:
                    break
                vals.append(repr(v[:200]) + (f" x{k}" if k > 1 else ""))
            more = f" ; ... còn {len(c) - len(vals)} giá trị, tự in ra" if len(vals) < len(c) else ""
            out.append(f"[{what}: người gõ tự do, {len(c)} giá trị khác nhau: {' ; '.join(vals)}{more}. Nếu đề hoặc quy chế có điều kiện dựa vào phần này: đưa hết các giá trị cho classify_notes rồi để script tra bảng kết quả, không tự viết danh sách từ khóa.]")
    return out


def summarize(p, n):
    ext = p.suffix.lower()
    try:
        if ext == ".pdf":
            t = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True).stdout
            t = re.sub(r"[ \t]{3,}", "   ", re.sub(r"\n\s*\n+", "\n", t)).replace("\f", "\n--- hết trang ---\n").strip()
            pages = t.count("--- hết trang ---") + 1
            if len(re.sub(r"\W|hết trang", "", t)) < 40 * pages:
                return f"(PDF dạng ảnh, {pages} trang: phải đọc bằng view_image hoặc read_scans) {' '.join(t.replace('--- hết trang ---', ' ').split())[:200]}"
            return _cap(t, n)
        if ext in (".xlsx", ".xlsm"):
            import openpyxl
            wb, out = openpyxl.load_workbook(p), []
            for ws in wb:
                out.append(f"[sheet {ws.title!r} {ws.dimensions} {ws.sheet_state}]")
                out += free_text(ws.iter_rows(values_only=True))
                for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 12)):
                    cells = [f"{c.coordinate}={c.value!r}" for c in row if c.value is not None]
                    if cells:
                        out.append(" ".join(cells))
                if ws.max_row > 12:
                    out.append("...")
            return _cap("\n".join(out), n)
        if ext == ".docx":
            import docx
            d = docx.Document(str(p))
            t = [x.text for x in d.paragraphs if x.text.strip()]
            t += [" | ".join(c.text for c in r.cells) for tb in d.tables for r in tb.rows]
            return _cap("\n".join(t), n)
        if ext in IMAGES:
            from PIL import Image
            return "(ảnh %dx%d: dùng view_image)" % Image.open(p).size
        if re.search(r"\.(tar|tgz|tar\.\w+|zip)$", p.name.lower()):
            if ext == ".zip":
                import zipfile
                names = zipfile.ZipFile(p).namelist()
            else:
                import tarfile
                names = tarfile.open(p).getnames()
            return _cap(f"(tệp nén, {len(names)} mục) " + ", ".join(names), 500)
        raw = p.read_bytes()
        if ext == ".gz":
            import gzip
            raw = gzip.decompress(raw)
            ext = Path(p.stem).suffix.lower()
        if b"\0" in raw[:4000]:
            return "(nhị phân)"
        t = raw.decode("utf-8", "replace")
        if ext in (".csv", ".log", ".tsv", ".jsonl"):
            ls, notes = t.splitlines(), []
            if ext in (".csv", ".tsv") and ls:
                import csv
                notes = free_text(csv.reader(ls, delimiter=max(",;\t|", key=ls[0].count)))
            return _cap("\n".join(ls[:8]), 1500) + (f"\n...(tổng {len(ls)} dòng)" if len(ls) > 8 else "") + "".join("\n" + x for x in notes)
        return _cap(t, n)
    except Exception as e:
        return f"(không đọc được: {type(e).__name__}: {e})"


def brief(roots, total, urls=()):
    """Tóm tắt mọi tệp để model khỏi mất lượt đọc từng tệp."""
    files = [p for r in roots for p in sorted(Path(r).rglob("*")) if p.is_file() and p.name not in (".session", ".gui_token")]
    out = ["Danh sách tệp:"] + [f"{p} ({p.stat().st_size} B)" for p in files[:120]]
    if len(files) > 120:
        out.append(f"... và {len(files) - 120} tệp nữa")
    order = {".pdf": 0, ".txt": 1, ".md": 1, ".docx": 1}
    left, seen, scans, skipped = total, {}, [], []
    for p in sorted(files, key=lambda p: order.get(p.suffix.lower(), 2)):
        key = (p.parent, p.suffix)
        seen[key] = seen.get(key, 0) + 1
        if p.suffix.lower() in IMAGES:
            continue
        if left <= 0:
            skipped.append(p)
            continue
        if p.suffix.lower() == ".pdf" and all(map(_is_scan, _pdf_pages(p))):
            scans.append(p)
            seen[key] -= 1
            continue
        if seen[key] > (30 if p.stat().st_size < 1500 else 8):      # tệp nhỏ thì đọc nhiều hơn
            skipped.append(p)
            continue
        s = summarize(p, min(9000, left))
        left -= len(s)
        out.append(f"\n===== {p}\n{s}")
    if scans:
        out.append(f"\n===== {len(scans)} tệp PDF chỉ có ảnh, không có chữ (phải đọc bằng view_image hoặc read_scans): " + ", ".join(map(str, scans[:40])))
    if skipped:
        out.append(f"\n===== {len(skipped)} tệp CHƯA đọc sẵn, cần dùng thì tự đọc: " + ", ".join(map(str, skipped[:60])))
    for u in urls:
        try:
            out.append(crawl(u))
        except Exception as e:
            out.append(f"\n===== {u}: {type(e).__name__}: {e}")
    return "\n".join(out)


UNSAFE = re.compile(r"log-?out|dang-xuat|thoat|xoa|delete|huy|cancel|duyet/|approve|send|gui-", re.I)


FILE = re.compile(r"[\w .()-]+\.(pdf|png|jpe?g|webp|xlsx|docx|csv|txt)", re.I)


def attach(urls, limit=10):
    """Tải sẵn tệp đính kèm gặp trên trang về /tmp/dinh_kem, kèm nội dung chữ nếu có."""
    out, folder, urls, used = [], Path("/tmp/dinh_kem"), list(dict.fromkeys(u.split("#")[0] for u in urls)), {}
    for u in urls[:limit]:
        r = web.get(u)
        name = Path(re.split(r"[/=]", urllib.parse.unquote(u))[-1]).name
        if r.status != 200 or re.search(r"html|json", r.r.headers.get("content-type", "")) or not name:
            continue
        if used.setdefault(name, u) != u:      # hai tệp trùng tên ở hai trang: thêm mã trang vào tên
            name = "_".join(re.findall(r"[\w.-]+", urllib.parse.unquote(urllib.parse.urlsplit(u).path + "_" + urllib.parse.urlsplit(u).query))[-3:-1] + [name])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(r.content)
        out.append(f"\n===== Tệp đính kèm {u} đã tải về {folder / name}\n{summarize(folder / name, 4000)}")
    if len(urls) > limit:
        out.append(f"\n===== Còn {len(urls) - limit} tệp đính kèm CHƯA tải: {' '.join(urls[limit:])[:1500]}")
    return "\n".join(out)


API = re.compile(r"""["'`](/(?:[\w.-]+/)*api/(?:\$\{[^}]*\}|[^"'`\s?$])*)[^"'`]*["'`]\s*(,)?""")


def spa(page):
    """Ứng dụng một trang: giao diện dựng bằng JavaScript nên HTML trống. Đọc mã JavaScript mà trang nạp để liệt kê API, rồi lấy mẫu dữ liệu (chỉ GET)."""
    srcs = [urllib.parse.urljoin(page.url, t["src"]) for t in page.soup.find_all("script", src=True)]
    js = "\n".join(web.get(u).html for u in srcs if urllib.parse.urlsplit(u).netloc == urllib.parse.urlsplit(page.url).netloc)
    calls = {}      # đường dẫn -> {"get": bool, "post": [vị trí]}
    for m in API.finditer(js):
        path = re.sub(r"\$\{[^}]*\}", "{id}", m[1])
        # tham số thứ hai là đối tượng hoặc biến giá trị: lời gọi ghi dữ liệu
        write = m[2] and re.match(r"\s*(\{|[a-z]\)|body|data|values|payload)", js[m.end():])
        c = calls.setdefault(path, {"get": False, "post": []})
        c["post"].append((m.start(), m.end())) if write else c.__setitem__("get", True)
    if not calls:
        return ""
    (HOME / "json_api").touch()
    flat = [p for p, c in calls.items() if c["get"] and "{id}" not in p]
    out, live = [], {}
    for p, r in web.many(flat).items():
        if r.status != 200 or "json" not in r.r.headers.get("content-type", ""):
            continue
        d = r.json()
        rows = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list) and v and isinstance(v[0], dict)), None) if "items" in d or len(d) < 5 else None
        live[p] = rows
        if rows is None:
            out.append(f"GET {p} -> {_cap(json.dumps(d, ensure_ascii=False), 1500)}")
        else:
            total = d.get("total", "?") if isinstance(d, dict) else len(d)
            if len(rows) == total and total <= 8:
                out.append(f"GET {p} -> danh sách, đủ {total} dòng: {_cap(json.dumps(rows, ensure_ascii=False), 6000)}")
            else:
                out.append(f"GET {p} -> danh sách, tổng {total} dòng, dòng mẫu: {_cap(json.dumps(rows[:1], ensure_ascii=False), 700)}")
    root = lambda p: p.split("/{id}")[0]
    seg = lambda p: re.sub(r"/api/(v\d+/)?", "|", p).split("|")[-1].split("/")[0]
    alive, other = {seg(p) for p in live}, []
    for p, c in calls.items():      # một bản ghi chi tiết mẫu của mỗi danh sách
        rows = live.get(root(p))
        if c["get"] and p.count("{id}") == 1 and p.endswith("/{id}") and seg(p) in alive:
            key = next((v for v in rows[0].values() if isinstance(v, (str, int))), None) if rows else None
            r = web.get(p.replace("{id}", urllib.parse.quote(str(key)))) if key is not None else None
            out.append(f"GET {p}" + (f" -> mẫu {key}: {_cap(json.dumps(r.json(), ensure_ascii=False), 1000)}" if r is not None and r.status == 200 else ""))
        elif c["get"] and "{id}" in p:
            other.append(p)
    if other:
        out.append("GET khác có trong mã: " + ", ".join(other))
    end, posts = 0, []
    for p, c in calls.items():
        for a, b in c["post"]:
            if seg(p) in alive:
                posts.append((a, b, p))
    ctx = []
    for a, b, p in sorted(posts):
        ctx.append(f"POST {p}   <- {re.sub(chr(92) + 's+', ' ', js[max(end, a - 650):b + 60])}")
        end = b
    head = ("\n===== Phần mềm là ỨNG DỤNG MỘT TRANG (JavaScript): các trang HTML đều trống, dữ liệu lấy qua API JSON cùng địa chỉ. Hệ thống đã đọc mã giao diện và liệt kê API dưới đây; không cần đọc lại tệp .js.\n"
            "Đọc: web.all('/api/...') trả về ĐỦ mọi dòng của danh sách (list[dict], tự sang trang; lọc bằng Python); web.get('/api/.../MÃ').json() lấy chi tiết. "
            "Ghi: web.post('/api/...', {'truong': 'giá trị'}) (tự gửi dạng JSON), tên trường xem ở đoạn mã giao diện kèm theo (name: ... trong hộp thoại).\n")
    tpl = next((p for p, c in calls.items() if c["get"] and re.search(r"attach|file|tep|dinh-kem", p) and p.count("{id}") == 1), None)
    names = [v for rows in live.values() if rows and len(rows) <= 8 for r in rows for v in r.values() if isinstance(v, str) and FILE.fullmatch(v)] if tpl else []
    return (head + "\n".join(out) + "\n--- Thao tác ghi, kèm đoạn mã giao diện gọi nó ---\n" + _cap("\n".join(ctx), 9000)
            + attach([tpl.replace("{id}", urllib.parse.quote(v)) for v in names]))


def crawl(start, limit=14):
    """Lướt trước (chỉ GET) trang đầu, các trang trong menu và một trang chi tiết mẫu của mỗi danh sách."""
    out, seen, files, first = [], set(), [], web.get(start)
    if len(first.lines) < 300 and first.soup.find("script", src=True):
        try:
            found = spa(first)
        except Exception as e:
            found = f"\n===== Ứng dụng một trang, chưa tự liệt kê được API ({type(e).__name__}: {e}); đọc các tệp .js mà trang nạp."
        if found:
            return found
    host = urllib.parse.urlsplit(first.url).netloc
    queue = [(first.url, first, 0)]
    while queue and len(out) < limit:
        url, page, depth = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        page = page or web.get(url)
        if page.status != 200 or "html" not in page.r.headers.get("content-type", ""):
            continue
        out.append(f"\n===== web.get({urllib.parse.urlsplit(url)._replace(scheme='', netloc='').geturl()!r})\n" + _cap(render(page.soup, max_rows=3), 2200))
        soup = page.soup
        files += [urllib.parse.urljoin(page.url, e.get("href") or e.get("src")) for e in soup.find_all(["a", "img"]) if FILE.search((e.get("href") or e.get("src") or "").split("#")[0][-60:])] if depth == 2 or len(soup.find_all("tr")) <= 20 else []
        if depth == 2:
            continue
        # bảng ngắn thì mở mọi dòng, bảng dài lấy một liên kết mẫu; ngoài bảng lấy hết (menu)
        links = [a for t in soup.find_all("table") for r in (lambda rs: rs if len(rs) <= 9 else rs[:2])(t.find_all("tr")) for a in r.find_all("a", href=True)[:1]]
        menu = [a for a in soup.find_all("a", href=True) if not a.find_parent("table") and not PAGER.fullmatch(a.get_text(" ", strip=True))]
        for a, d in [(a, 1) for a in menu] + [(a, 2) for a in links]:
            u = urllib.parse.urljoin(page.url, a["href"]).split("#")[0]
            if urllib.parse.urlsplit(u).netloc == host and not UNSAFE.search(u) and u not in seen:
                queue.append((u, None, d))
    return "\n".join(out) + attach([u for u in files if urllib.parse.urlsplit(u).netloc == host])


def outputs(want=()):
    """Nội dung /app/output; `want`: các đường dẫn đề bài nêu, kết thúc bằng / nghĩa là thư mục phải có tệp."""
    files = [p for p in sorted(Path("/app/output").rglob("*")) if p.is_file()]
    if not files:
        return "(TRỐNG: chưa có tệp nào)"
    lost = [w for w in want if not (any(str(p).startswith(w) for p in files) if w.endswith("/") else Path(w).exists())]
    out = [f"!! CHƯA CÓ: đề bài nêu {w} nhưng chưa có {'tệp nào trong đó' if w.endswith('/') else 'tệp này'}" for w in lost]
    if len(files) > 15:
        out.append(f"Có {len(files)} tệp, chỉ in nội dung 15 tệp đầu; còn lại: " + ", ".join(str(p.relative_to("/app/output")) for p in files[15:200]))
    for p in files[:15]:
        s = summarize(p, 3500)
        if p.suffix == ".json":
            try:
                json.loads(p.read_text("utf-8"))
            except Exception as e:
                s += f"\n!! JSON KHÔNG HỢP LỆ: {e}"
        out.append(f"===== {p} ({p.stat().st_size} B)\n{s}")
    return "\n".join(out)


if __name__ == "__main__":
    cmd, req = sys.argv[1], json.loads(sys.stdin.read() or "{}")
    if cmd == "view":
        print(json.dumps(view(req["items"])))
    elif cmd == "gui":
        print(json.dumps(gui(req)))
    elif cmd == "brief":
        print(brief(req["roots"], req["total"], req.get("urls", ())))
    elif cmd == "sheets":
        print(json.dumps(sheets(req["paths"], req.get("least", 0))))
    elif cmd == "save":
        Path(req["path"]).write_text(json.dumps(req["data"], ensure_ascii=False, indent=1), "utf-8")
    elif cmd == "load":
        print(json.dumps([base64.b64encode(Path(f).read_bytes()).decode() for f in req["files"]]))
    elif cmd == "strips":
        print(json.dumps(strips(req["paths"])))
    elif cmd == "copies":
        print(keep_copies(req["pages"], req["text"]))
    elif cmd == "outputs":
        print(outputs(req.get("want", ())))
