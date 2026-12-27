"""Kiểm bộ so khung: mẫu của mọi đề đọc được, và liệt kê kết quả cũ bị báo lệch.  python3 test_shape.py [jobs/<job> ...] (trong thư mục kit)"""
import glob, re, sys
from pathlib import Path
sys.path.insert(0, ".")
from vharness import shape

need, got = 0, {}
for f in sorted(glob.glob("tasks/*/*/instruction.md")):
    t = Path(f).read_text("utf-8")
    name = f.split("/")[-2]
    got[name] = shape.templates(t)
    want = {x for x in re.findall(r"/app/output/[\w./-]+\.(?:json|csv)\b", t)}
    need += 1
    if want != set(got[name]):
        print("THIẾU MẪU", name, want - set(got[name]))
print(need, "đề,", sum(bool(v) for v in got.values()), "đề có mẫu")

d = shape.parse('{"dieu_chinh": [{"ma_hang": "<mã>", "so_luong": <số có dấu>, "loai": "A" | "B" | null}], "tong": 0}')
item = {"ma_hang": "X", "so_luong": -1, "loai": "A"}
ok = {"dieu_chinh": [item], "tong": 5}
assert shape.compare(ok, d) == []
assert shape.compare({"dieu_chinh": [], "tong": 0}, d) == []
for bad in ([item], {"dieu_chinh": [item]}, {**ok, "them": 1}, {**ok, "tong": "5"}, {**ok, "dieu_chinh": [{**item, "loai": "C"}]},
            {**ok, "dieu_chinh": [{**item, "so_luong": "-1"}]}, {**ok, "dieu_chinh": {"X": -1}}):
    assert shape.compare(bad, d), bad
free = shape.parse('{"YC-...": {"status": "DONE" | "REFUSED", "ma": <mã lý do, hoặc null>}}')
assert shape.compare({"YC-1": {"status": "DONE", "ma": None}}, free) == []
assert shape.compare({"YC-1": {"status": "XONG", "ma": None}}, free) and shape.compare({"YC-1": {"status": "DONE"}}, free)
print("tự kiểm ĐẠT")

n = bad = 0
for job in sys.argv[1:]:
    for a in sorted(Path(job).glob("*__*")):
        forms = got.get(a.name.split("__")[0], {})
        for f, ts in forms.items():
            for p in a.glob("artifacts" + f):
                n += 1
                m = shape.misfit(p.read_text("utf-8", "replace"), ts)
                if m:
                    bad += 1
                    print("LỆCH", p.parts[1], a.name, m[:3])
print(n, "tệp đã so,", bad, "tệp lệch khung")
