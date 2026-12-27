"""Đo người soát trên các lượt chạy cũ đã biết đúng/sai (chạy trong thư mục kit):
python3 /src/dev/review_eval.py <số lần mỗi ca> [--kw review_effort=medium ...] <+|-><job>/<tên lượt>...
Dấu + là lượt có kết quả đúng (người soát phải nói không có lỗi), dấu - là lượt sai (phải nêu được lỗi)."""
import asyncio, glob, json, os, re, subprocess, sys, time, types
from pathlib import Path
sys.path.insert(0, ".")
import openai
from harbor.models.trajectories import Trajectory
from vharness import prompts
from vharness.agent import VAgent

DATA = Path("/var/lib/docker/volumes/vnpt_kit/_data")
env = dict(l.split("=", 1) for l in (DATA / ".env.key2").read_text().splitlines() if "=" in l)
if os.environ.get("RSYS"):
    prompts.REVIEW_SYSTEM = Path(os.environ["RSYS"]).read_text("utf-8")
kw, args = {}, sys.argv[2:]
while "--kw" in args:
    i = args.index("--kw"); k, v = args[i + 1].split("=", 1); kw[k] = v; del args[i:i + 2]


def load(name):
    d = Path(glob.glob(f"jobs/{name}*")[0])
    t = Trajectory.model_validate(json.loads((d / "agent/trajectory.json").read_text("utf-8")))
    a = VAgent.__new__(VAgent)
    a.logger = types.SimpleNamespace(warning=lambda f, *x: print("  !", f % x))
    first = t.steps[1].message
    a.instruction = re.search(r"<de_bai>\n(.*?)\n</de_bai>", first, re.S)[1]
    a.brief = re.search(r"<tai_lieu>\n(.*)\n</tai_lieu>", first, re.S)[1]
    a.steps = [s for s in t.steps if (s.extra or {}).get("kind") != "review"]
    a.by_short = {n.split("/")[-1]: n for n in env["VNPTAI_MODELS"].split(",")}
    a.model, a.gui_base, a.viewed, a.no_stream, a.calls = a.by_short["v-pro"], None, [], False, []
    a.review_model, a.review_effort = kw.get("review_model", "v-pro"), kw.get("review_effort", "low")
    a.budget, a.t0, a.n_in, a.n_out, a.waited = 400, time.monotonic(), 0, 0, 0
    a.think = []
    a.record_agent = lambda r, *x, **k: a.think.append(getattr(r.choices[0].message, 'reasoning_content', '') or '')
    app = Path("/app/output")
    if app.is_symlink():
        app.unlink()
    app.symlink_to((d / "artifacts/app/output").resolve())
    want = VAgent.named(a.instruction)
    r = subprocess.run([sys.executable, "/src/vharness/assets/hx.py", "outputs"], input=json.dumps({"want": want}), capture_output=True, text=True, env={**os.environ, "PYTHONPATH": "/tmp/hn/lib", "PYTHONIOENCODING": "utf-8"})
    return d, a, r.stdout or r.stderr


async def main():
    gate, tot = asyncio.Semaphore(3), {"+": [0, 0], "-": [0, 0]}
    cases = [(c[0], *load(c[1:])) for c in args]
    async with openai.AsyncOpenAI(base_url=env["VNPTAI_BASE_URL"], api_key=env["VNPTAI_API_KEY"], timeout=200, max_retries=0) as client:
        async def one(sign, d, a, state):
            async with gate:
                a.client, a.t0 = client, time.monotonic()
                t0 = time.monotonic()
                s = await a.review(a.instruction, state)
                return s, time.monotonic() - t0
        for sign, d, a, state in cases:
            rs = await asyncio.gather(*(one(sign, d, a, state) for _ in range(int(sys.argv[1]))))
            good = sum(s == "" if sign == "+" else bool(s) for s, _ in rs)
            tot[sign][0] += good; tot[sign][1] += len(rs)
            print(f"{sign} {d.parent.name}/{d.name}: đạt {good}/{len(rs)}, không soát được {sum(s is None for s, _ in rs)}, {sum(t for _, t in rs) / len(rs):.0f}s, ra TB {a.n_out // len(rs)}", flush=True)
            for s, _ in rs:
                if s and "-v" in sys.argv or (s and sign == "+") or (s and "--say" in os.environ.get("RV", "")):
                    print("     ", re.sub(r"\s+", " ", s)[:600], flush=True)
    if os.environ.get("THINK"):
        for _, d, a, _ in cases:
            Path(f"/tmp/think_{d.name[:40]}.txt").write_text("\n\n########\n\n".join(a.think), "utf-8")
    print("lượt đúng được cho qua:", *tot["+"], "| lượt sai bị phát hiện:", *tot["-"])

asyncio.run(main())
