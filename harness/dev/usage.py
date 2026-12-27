"""Đếm token đã dùng theo từng key và từng ngày (hạn mức đặt lại lúc 00:00 giờ Việt Nam).
python usage.py              -> bảng hôm nay của cả hai key
python usage.py --all        -> mọi ngày
Job thuộc key nào: run.sh ghi tên job vào <_data>/key2_jobs khi chạy bằng key 2, còn lại là key 1.
Không tính được: lượt gọi quá giờ, yêu cầu dự phòng bị hủy, lượt gọi thử ngoài harness.
"""
import glob, json, os, sys
from collections import Counter
from datetime import datetime, timedelta, timezone

QUOTA = {"v-pro": 40e6, "v-flash": 60e6, "v-swift": 50e6, "TỔNG": 150e6}
DATA = "/var/lib/docker/volumes/vnpt_kit/_data"
cache = {}


def today():
    return (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")


def count(key=None, day=None):
    """Counter theo (key, ngày, model); có key và day thì trả về Counter theo model."""
    try:
        second = set(open(f"{DATA}/key2_jobs").read().split())
    except OSError:
        second = set()
    for f in glob.glob(f"{DATA}/kit/jobs/*/*/agent/trajectory.json"):
        try:
            mt = os.path.getmtime(f)
            if cache.get(f, (0,))[0] == mt:
                continue
            c = Counter()
            for s in json.load(open(f, encoding="utf-8"))["steps"]:
                m = s.get("metrics")
                if m:
                    d = (datetime.fromisoformat(s["timestamp"].replace("Z", "+00:00")) + timedelta(hours=7)).strftime("%Y-%m-%d")
                    c[d, s["model_name"].split("/")[-1]] += m["prompt_tokens"] + m["completion_tokens"]
            cache[f] = (mt, c)
        except (OSError, ValueError):      # tệp đang được ghi dở
            continue
    t = Counter()
    for f, (_, c) in cache.items():
        k = 2 if f.split("/")[-4] in second else 1
        for (d, m), n in c.items():
            t[k, d, m] += n
            t[k, d, "TỔNG"] += n
    if key is None:
        return t
    return Counter({m: t[key, day or today(), m] for m in QUOTA})


def line(t):
    return " | ".join(f"{k}: {t[k] / 1e6:.2f}/{q / 1e6:.0f} triệu ({100 * t[k] / q:.1f}%)" for k, q in QUOTA.items())


if __name__ == "__main__":
    t = count()
    for k, d in sorted({(k, d) for k, d, _ in t} | {(1, today()), (2, today())}):
        if d == today() or "--all" in sys.argv:
            print(f"key {k}, {d}: " + line(Counter({m: t[k, d, m] for m in QUOTA})))
