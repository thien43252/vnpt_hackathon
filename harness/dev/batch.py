"""Chạy một batch chính thức có canh sự cố: python batch.py <mã batch> [--start yyyymmddHHMM giờ Việt Nam]
Mất mạng tới gateway, máy vừa ngủ dậy hoặc sắp hết pin thì ngắt batch như bấm Ctrl-C, chờ ổn rồi chạy tiếp bằng
`track2 batch resume` (kit tự chạy lại đúng lượt bị ngắt, giữ nguyên các lượt đã xong). Không bao giờ ngắt vì lý do khác,
nên không có chuyện chọn lại kết quả. Batch đã có thư mục job (ví dụ sau khi máy tắt) thì chạy tiếp luôn.
"""
import argparse, fcntl, json, os, signal, subprocess, sys, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, "/src/dev")
import usage

p = argparse.ArgumentParser()
p.add_argument("batch_id")
p.add_argument("--start", default="0")
p.add_argument("--agent", default="vharness.agent:VAgent")
p.add_argument("-n", default="1")
p.add_argument("--fake-off", default="/khong-co", help="tệp này tồn tại thì coi như mất mạng (để thử)")
a = p.parse_args()

DATA = Path(usage.DATA)
KIT, ENV = DATA / "kit", DATA / ".env.key2"
JOB = KIT / "jobs" / a.batch_id
BASE = next(x.split("=", 1)[1].strip() for x in ENV.read_text().splitlines() if x.startswith("VNPTAI_BASE_URL="))
INFRA = {"ServiceUnavailableError", "InternalServerError", "APIConnectionError", "RateLimitError", "CancelledError"}
MARK = f"/tmp/{a.batch_id}"


def say(s):
    print((datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%d/%m %H:%M:%S"), s, flush=True)


def online():
    if os.path.exists(a.fake_off):
        return False
    try:
        urllib.request.urlopen(BASE.rstrip("/") + "/models", timeout=10).close()
    except urllib.error.HTTPError:      # không gửi key nên gateway từ chối: vẫn là tới được
        return True
    except Exception:
        return False
    return True


def battery():
    """Phần trăm pin khi đang không cắm điện, 100 nếu có điện hoặc không đọc được."""
    try:
        S = Path("/sys/class/power_supply")
        if any(f.read_text().strip() == "1" for f in S.glob("AC*/online")):
            return 100
        return min(int(f.read_text()) for f in S.glob("BAT*/capacity"))
    except (OSError, ValueError):
        return 100


def full():
    return usage.count(2)["v-pro"] >= 0.97 * usage.QUOTA["v-pro"]


def results():
    out = []
    for f in JOB.glob("*__*/result.json"):
        try:
            out.append((json.loads(f.read_text(encoding="utf-8")).get("exception_info") or {}).get("exception_type"))
        except (OSError, ValueError):
            out.append("hỏng tệp")
    return out


def wait_ready():
    good, told = 0, ""
    while good < 6:      # ổn liên tục 30 giây
        why = "mất mạng" if not online() else "pin yếu" if battery() < 25 else "hết hạn mức ngày" if full() else ""
        if why and why != told:
            say(f"chờ: {why}")
        told, good = why or told, 0 if why else good + 1
        time.sleep(5)


def stop(proc):
    for sig, sec in ((signal.SIGINT, 120), (signal.SIGINT, 60), (signal.SIGKILL, 10)):
        try:
            os.killpg(proc.pid, sig)
            proc.wait(sec)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is not None:
            break
    clean()


def clean():
    """Dừng tiến trình và dọn container còn sót của batch này, kể cả sau khi máy tắt đột ngột."""
    subprocess.run([sys.executable, "/src/dev/stop.py", a.batch_id], capture_output=True)


def once():
    """Chạy hoặc chạy tiếp tới khi tiến trình tự thoát hoặc phải ngắt. Trả về lý do ngắt, "" nếu tự thoát."""
    tail = ["--env-file", str(ENV)]
    if (JOB / "config.json").is_file():
        clean()
        cmd = ["track2", "batch", "resume", a.batch_id, *tail]
    else:
        cmd = ["track2", "batch", "run", "--batch-id", a.batch_id, "--agent-import-path", a.agent, "-n", a.n, *tail]
    say(" ".join(cmd[:4]))
    with open(MARK + ".out", "a") as log:
        proc = subprocess.Popen(cmd, cwd=KIT, stdout=log, stderr=log, start_new_session=True)
    bad, last, tick = None, time.time(), 0
    while proc.poll() is None:
        time.sleep(5)
        ok, now = online(), time.time()
        bad = None if ok else bad or now
        tick += 1
        why = ("mất mạng" if bad and now - bad >= 30 else "máy vừa ngủ dậy" if now - last > 90 else "pin yếu" if battery() < 12
               else "hết hạn mức ngày" if tick % 12 == 0 and full() else "")
        last = now
        if why:
            say(f"ngắt vì {why}, đã xong {len(results())} lượt")
            stop(proc)
            return why
    say(f"tiến trình thoát, mã {proc.returncode}, {len(results())} lượt")
    return ""


lock = open(MARK + ".khoa", "w")      # giữ tới khi tiến trình kết thúc, chặn chạy trùng cùng một batch
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(f"{a.batch_id} đang có một bộ canh khác chạy")
say(f"hẹn chạy {a.batch_id} từ {a.start}")
while (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y%m%d%H%M") < a.start:
    time.sleep(20)
jobs = DATA / "key2_jobs"
if a.batch_id not in jobs.read_text().split():
    with open(jobs, "a") as f:
        f.write(a.batch_id + "\n")
wait_ready()
Path(MARK + ".bat_dau").write_text("x")
own = 0      # số lần tiến trình tự thoát mà batch chưa trọn
while own < 4:
    if once():
        wait_ready()
        continue
    r = results()
    if len(r) >= 100 and not INFRA & set(r):
        break
    own += 1
    wait_ready()
r = results()
say(f"KẾT THÚC: {len(r)} lượt, lỗi: {[x for x in r if x]}")
Path(MARK + ".xong").write_text("x")
