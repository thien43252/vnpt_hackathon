"""Canh hạn mức trong ngày của một model trên một key: python guard.py <phần trăm> <model> <key>
Chạm ngưỡng thì dừng mọi job đang dùng model đó bằng key đó và ghi khóa đến hết ngày để run.sh không chạy tiếp. Chạy mãi, sang ngày mới tính lại từ đầu."""
import os, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, "/src/dev")
import usage

LIMIT, MODEL, KEY = float(sys.argv[1]), sys.argv[2], int(sys.argv[3])
LOCK = Path(usage.DATA) / (f"k2_{MODEL}_lock" if KEY == 2 else f"{MODEL}_lock")
OPEN = Path(usage.DATA) / "mo_khoa"      # chứa ngày nào thì trong ngày đó mọi chốt ngừng tác dụng


def read(p):
    return p.read_text().strip() if p.exists() else ""


def using():
    """Tên các job đang chạy dùng MODEL bằng KEY."""
    out = set()
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                c = open(f"/proc/{p}/cmdline", "rb").read().decode("utf-8", "replace").split("\0")
            except OSError:
                continue
            if "--job-name" not in c:
                continue
            j = c[c.index("--job-name") + 1]
            roles = {next((a.split("=", 1)[1] for a in c if a.startswith(k + "=")), d) for k, d in (("model", "v-pro"), ("gui_model", "v-pro"), ("review_model", "v-pro"), ("read_model", "v-flash"))}
            if MODEL in roles and (KEY == 2) == (j in open(f"{usage.DATA}/key2_jobs").read().split()):
                out.add(j)
    return out


while True:
    t = usage.count(KEY)
    pct = 100 * t[MODEL] / usage.QUOTA[MODEL]
    locked = read(LOCK) in ("luon", usage.today())
    if read(OPEN) != usage.today() and (pct >= LIMIT or locked) and (jobs := using()):
        if not locked:
            LOCK.write_text(usage.today())
            print(f"{usage.today()} key {KEY} {MODEL} {pct:.1f}%: chạm ngưỡng {LIMIT}%. {usage.line(t)}", flush=True)
        for j in jobs:
            print("dừng", j, subprocess.run([sys.executable, "/src/dev/stop.py", j], capture_output=True, text=True).stdout.replace("\n", "; "), flush=True)
    time.sleep(10)
