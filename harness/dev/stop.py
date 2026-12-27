"""Dừng một job do mình chạy và dọn container của nó: python /src/dev/stop.py <tên job>"""
import os, signal, subprocess, sys, time
from pathlib import Path
job = sys.argv[1]


def find():
    out = []
    for p in os.listdir("/proc"):
        if p.isdigit() and int(p) != os.getpid():
            try:
                c = open(f"/proc/{p}/cmdline", "rb").read().decode("utf-8", "replace").split("\0")
            except OSError:
                continue
            if "--job-name" in c and c[c.index("--job-name") + 1] == job:
                out.append(int(p))
    return out


for p in find():
    os.kill(p, signal.SIGINT)
for _ in range(30):
    if not find():
        break
    time.sleep(1)
trials = [d.name.lower() for d in Path(f"/var/lib/docker/volumes/vnpt_kit/_data/kit/jobs/{job}").glob("*__*")]
up = subprocess.run(["docker", "ps", "-a", "--format", '{{.Label "com.docker.compose.project"}}'], capture_output=True, text=True).stdout.split()
for proj in sorted(set(up)):
    if any(proj.endswith("__env") and proj[:-5] == t.replace(".", "-") for t in trials):
        subprocess.run(["docker", "compose", "-p", proj, "down", "-v", "--remove-orphans"], capture_output=True)
        print("đã dọn", proj)
print("còn chạy:", find())
