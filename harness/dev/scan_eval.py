"""Chạy riêng bước chép trang ảnh: python3 /src/dev/scan_eval.py <model ngắn> <thư mục trong xdev-main>... ; lưu bản chép ở /tmp/scan_<model>/ (chạy trong thư mục kit)"""
import asyncio, os, subprocess, sys, time, types
from pathlib import Path
sys.path.insert(0, ".")
import openai
from vharness.agent import VAgent

env = dict(l.split("=", 1) for l in open(".env.team").read().splitlines() if "=" in l)


class Env:      # thay cho environment của harbor
    async def exec(self, command, cwd=None, env=None, timeout_sec=60, **_):
        e = [x for k, v in (env or {}).items() for x in ("-e", f"{k}={v}")]
        p = await asyncio.create_subprocess_exec("docker", "exec", "-i", *e, "xdev-main", "sh", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        o, r = await p.communicate(command.encode())
        return types.SimpleNamespace(stdout=o.decode(), stderr=r.decode(), return_code=p.returncode)


async def main(short, folders):
    a = VAgent.__new__(VAgent); a.by_short, a.read_model = {}, "v-flash"
    a.logger = types.SimpleNamespace(warning=lambda f, *x: print("  !", f % x))
    a.env, a.model = Env(), next(m for m in env["VNPTAI_MODELS"].split(",") if m.strip().endswith(short)).strip()
    a.budget, a.no_stream, a.calls = 1e6, False, []
    a.record_agent = lambda *x, **k: None
    out = Path(f"/tmp/scan_{short}"); out.mkdir(exist_ok=True)
    async with openai.AsyncOpenAI(base_url=env["VNPTAI_BASE_URL"], api_key=env["VNPTAI_API_KEY"], timeout=120, max_retries=0) as a.client:
        for f in folders:
            a.t0, a.n_in, a.n_out, a.steps, a.side = time.monotonic(), 0, 0, [], []
            t = await a.scan([f], limit=300)
            (out / (f.strip("/").split("/")[3] + ".txt")).write_text(t, encoding="utf-8")
            print(f"{f}: {time.monotonic() - a.t0:.0f}s, vào {a.n_in}, ra {a.n_out}, {len(a.side)} lượt, {len(t)} ký tự;", t[t.index("CHƯA chép được"):][:300] if "CHƯA chép được" in t else "đủ trang", flush=True)
asyncio.run(main(sys.argv[1], sys.argv[2:]))
