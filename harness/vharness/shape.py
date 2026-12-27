"""So khung của tệp kết quả với mẫu ghi trong đề bài (thuần mã, không gọi model).

Mẫu trong đề là JSON viết cho người đọc: có `<mô tả>`, `...`, `"A" | "B" | null`, khóa kiểu `"PC-...."`.
`templates()` tìm mẫu của từng tệp, `misfit()` trả về các chỗ lệch khung; giá trị đúng hay sai không xét ở đây.
"""
from __future__ import annotations

import csv
import io
import json
import re

TOKEN = re.compile(r'\s*("(?:[^"\\]|\\.)*"|<[^>]*>|\.\.\.|…|[{}\[\],:|]|-?\d+(?:\.\d+)?|[^\s{}\[\],:|"<]+)')
LOOSE = re.compile(r"<|\.\.|…|X{3}|_{3}")      # chuỗi là chỗ điền, không phải giá trị cố định
KIND = {"obj": "đối tượng {...}", "arr": "danh sách [...]", "num": "số", "str": "chuỗi", "bool": "true/false", "null": "null"}


class _Parser:
    def __init__(self, text: str):
        self.t, i = [], 0
        while i < len(text):
            m = TOKEN.match(text, i)
            if not m:
                if text[i:].strip():
                    raise ValueError("không đọc được mẫu")
                break
            self.t.append(m.group(1))
            i = m.end()
        self.i = 0

    def peek(self) -> str:
        return self.t[self.i] if self.i < len(self.t) else ""

    def take(self, want: str | None = None) -> str:
        x = self.peek()
        if not x or (want and x != want):
            raise ValueError(f"mẫu: cần {want}, gặp {x!r}")
        self.i += 1
        return x

    def value(self) -> list[dict]:
        """Một giá trị là danh sách các khả năng (ngăn bởi dấu |)."""
        out = [self.one()]
        while self.peek() == "|":
            self.take()
            out.append(self.one())
        return out

    def one(self) -> dict:
        x = self.take()
        if x == "{":
            keys, free = {}, None
            while self.peek() != "}":
                if self.peek() in (",", "...", "…"):
                    self.take()
                    continue
                k = self.take()
                self.take(":")
                v = self.value()
                if not k.startswith('"') or LOOSE.search(k):
                    free = v
                else:
                    keys[json.loads(k)] = v
            self.take("}")
            return {"kind": "obj", "keys": keys, "free": free}
        if x == "[":
            item = None
            while self.peek() != "]":
                if self.peek() in (",", "...", "…"):
                    self.take()
                    continue
                v = self.value()
                item = item or v
            self.take("]")
            return {"kind": "arr", "item": item}
        if x.startswith('"'):
            s = json.loads(x)
            return {"kind": "str", "text": None if LOOSE.search(s) or not s else s}
        if x.startswith("<"):
            number = re.match(r"<\s*(số|tổng)\b", x, re.I) or re.search(r"số nguyên", x, re.I)
            return {"kind": "num" if number and "null" not in x else "any"}
        if x in ("true", "false"):
            return {"kind": "bool"}
        if x == "null":
            return {"kind": "null"}
        if re.fullmatch(r"-?\d+(\.\d+)?", x):
            return {"kind": "num"}
        if x in "{}[],:|":
            raise ValueError("mẫu hỏng")
        return {"kind": "any"}


def parse(text: str) -> list[dict]:
    p = _Parser(text)
    v = p.value()
    if p.peek():
        raise ValueError("mẫu còn thừa chữ")
    return v


def _kind(v) -> str:
    return ("null" if v is None else "bool" if isinstance(v, bool) else "num" if isinstance(v, (int, float))
            else "str" if isinstance(v, str) else "arr" if isinstance(v, list) else "obj")


def _show(alts: list[dict]) -> str:
    names = []
    for a in alts:
        if a["kind"] == "obj" and a["keys"]:
            names.append("đối tượng có khóa " + ", ".join(f'"{k}"' for k in a["keys"]))
        else:
            names.append(KIND.get(a["kind"], "giá trị"))
    return " hoặc ".join(dict.fromkeys(names))


def compare(v, alts: list[dict] | None, at: str = "", strict: bool = True) -> list[str]:
    if not alts or any(a["kind"] == "any" for a in alts):
        return []
    kind, where = _kind(v), at or "gốc của tệp"
    fit = [a for a in alts if a["kind"] == kind]
    if not fit:
        return [f"{where}: mẫu là {_show(alts)}, tệp đang là {KIND[kind]}"]
    if kind == "str":
        fixed = [a["text"] for a in alts if a["kind"] == "str"]
        if strict and len(fixed) > 1 and None not in fixed and v not in fixed:
            return [f"{where}: {json.dumps(v, ensure_ascii=False)} không thuộc các giá trị trong mẫu ({', '.join(fixed)})"]
        return []
    a = fit[0]
    if kind == "arr":
        out = []
        for i, x in enumerate(v):
            out += compare(x, a["item"], f"{at}[{i}]", False)
        return out
    if kind == "obj":
        out = []
        lost = [k for k in a["keys"] if k not in v]
        extra = [k for k in v if k not in a["keys"]] if a["free"] is None else []
        if lost:
            out.append(f"{where}: thiếu khóa " + ", ".join(f'"{k}"' for k in lost))
        if extra and a["keys"]:
            out.append(f"{where}: có khóa không nằm trong mẫu " + ", ".join(f'"{k}"' for k in extra[:6]))
        for k, x in v.items():
            out += compare(x, a["keys"].get(k, a["free"]), f'{at}."{k}"' if at else f'"{k}"')
        return out
    return []


def templates(instruction: str) -> dict[str, list]:
    """{tệp: [mẫu, ...]}. Mẫu JSON trong khối ``` thuộc về tệp .json nhắc gần nhất phía trước; mẫu trong dòng
    phải nằm cùng dòng, ngay sau tên tệp (chỗ khác thường chỉ là ví dụ cho một giá trị). Tệp .csv: số cột."""
    files = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"/app/output/[\w./-]+\.(?:json|csv)\b", instruction)]
    out: dict[str, list] = {}
    for pattern in (r"```\w*\n(.*?)```", r"(?<!`)`([^`\n]+)`(?!`)"):
        found: dict[str, list] = {}
        for m in re.finditer(pattern, instruction, re.S):
            before = [(end, f) for _, end, f in files if end < m.start()]
            if not before:
                continue
            (end, f), text, between = before[-1], m.group(1).strip(), instruction[before[-1][0]:m.start()]
            if not pattern.startswith("```") and ("\n" in between or "ví dụ" in between.lower() or "vd." in between.lower()):
                continue
            if f.endswith(".csv"):
                if re.fullmatch(r"[^,;{}\[\]\n]+(,[^,;{}\[\]\n]+)+", text):
                    found.setdefault(f, []).append(text.count(",") + 1)
                continue
            if text[:1] not in "{[":
                continue
            try:
                t = parse(text)
            except ValueError:
                continue
            if t[0].get("keys") or t[0].get("free") or t[0].get("item"):      # `[]`, `{}` chỉ là cách ghi danh sách rỗng
                found.setdefault(f, []).append(t)
        for f, ts in found.items():
            out.setdefault(f, ts)
    return out


def misfit(text: str, forms: list, most: int = 6) -> list[str]:
    """Các chỗ nội dung tệp lệch khung; tệp có nhiều mẫu thì lấy mẫu khớp nhất."""
    text = text.lstrip("\ufeff")
    if isinstance(forms[0], int):
        best = [f"dòng {i}: {len(r)} cột, mẫu có {forms[0]} cột (giá trị chứa dấu phẩy phải đặt trong ngoặc kép)"
                for i, r in enumerate(csv.reader(io.StringIO(text)), 1) if r and len(r) != forms[0]]
    else:
        try:
            v = json.loads(text)
        except ValueError as e:
            return [f"không phải JSON hợp lệ ({e})"]
        best = min((compare(v, t) for t in forms), key=len)
    return best[:most] + ([f"... và {len(best) - most} chỗ khác"] if len(best) > most else [])
