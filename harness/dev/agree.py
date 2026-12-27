"""Task public không có bộ chấm: so kết quả giữa các lượt độc lập để tìm task không ổn định.

python agree.py jobs/a jobs/b ...   -> in các task có kết quả lệch nhau hoặc lượt có vấn đề.
Các lượt giống nhau KHÔNG chứng minh là đúng; lệch nhau thì chắc chắn có lượt sai.
"""
import json, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, "/tmp/pl")
DROP = {"sent_at", "created_at", "updated_at", "tao_luc", "body", "subject", "id"}


def norm(v):
    if isinstance(v, dict):
        return {k: norm(x) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return sorted((norm(x) for x in v), key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))
    return v


def load(p: Path):
    if p.suffix == ".json":
        try:
            return norm(json.loads(p.read_text("utf-8")))
        except ValueError:
            return "JSON HỎNG"
    if p.suffix == ".xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(p)
        return {f"{ws.title}!{c.coordinate}": str(c.value) for ws in wb for r in ws.iter_rows() for c in r if c.value is not None}
    return p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n").strip().splitlines()


def diffdb(p: Path):
    rows = []
    for line in p.read_text("utf-8").splitlines():
        r = json.loads(line)
        row = r.get("row") or r
        rows.append(json.dumps({**{k: v for k, v in r.items() if k != "row"}, "row": {k: v for k, v in row.items() if k not in DROP}}, ensure_ascii=False, sort_keys=True))
    return sorted(rows)


runs = defaultdict(list)
for job in sys.argv[1:]:
    for d in sorted(p.parent for p in Path(job).glob("*/result.json")):
        art, got = d / "artifacts", {}
        for p in sorted(art.rglob("*")):
            if not p.is_file():
                continue
            if "output" in p.parts:
                got["/".join(p.parts[p.parts.index("output") + 1:])] = load(p)
            elif p.name == "db_diff.jsonl":
                got["DB"] = diffdb(p)
        r = json.loads((d / "result.json").read_text())
        runs[r["task_name"].split("/")[-1]].append((d, got, (r.get("exception_info") or {}).get("exception_type")))

bad = 0
for t, rs in sorted(runs.items()):
    msgs = [f"{d.parent.name}: {e}" for d, _, e in rs if e]
    msgs += [f"{d.parent.name}: KHÔNG CÓ OUTPUT" for d, g, _ in rs if not [k for k in g if k != "DB"]]
    base = rs[0][1]
    for d, g, _ in rs[1:]:
        for k in sorted(set(base) | set(g)):
            a, b = base.get(k), g.get(k)
            if a == b:
                continue
            if isinstance(a, dict) and isinstance(b, dict):
                delta = {x: (a.get(x), b.get(x)) for x in {*a, *b} if a.get(x) != b.get(x)}
            elif isinstance(a, list) and isinstance(b, list):
                sa, sb = ({json.dumps(x, ensure_ascii=False) for x in v} for v in (a, b))
                delta = {"chỉ A": sorted(sa - sb)[:6], "chỉ B": sorted(sb - sa)[:6]}
            else:
                delta = (a, b)
            msgs.append(f"{rs[0][0].parent.name} vs {d.parent.name} {k}: {json.dumps(delta, ensure_ascii=False)[:900]}")
    bad += bool(msgs)
    print(("LỆCH " if msgs else "ok   ") + t + f" ({len(rs)} lượt)")
    for m in msgs:
        print("     ", m)
print(f"{len(runs) - bad}/{len(runs)} task thống nhất")
