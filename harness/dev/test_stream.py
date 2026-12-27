"""Kiểm tra call()/stream() của agent với gateway giả: treo, đứt luồng, 429, không hỗ trợ luồng. Chạy: python dev/test_stream.py"""
import asyncio, json, sys, time, logging
sys.path.insert(0, "/src")
import openai
from vharness import agent as A

A.FIRST = A.STALL = 2
PLAN, HITS = [], []


def sse(*chunks):
    return b"".join(b"data: " + json.dumps(c).encode() + b"\n\n" for c in chunks) + b"data: [DONE]\n\n"


def ch(delta, fin=None, usage=None):
    return {"id": "r1", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [{"index": 0, "delta": delta, "finish_reason": fin}], "usage": usage}


GOOD = [ch({"role": "assistant", "reasoning_content": "ng"}), ch({"reasoning_content": "hĩ"}),
        ch({"tool_calls": [{"index": 0, "id": "a", "type": "function", "function": {"name": "bash", "arguments": "{\"comm"}}]}),
        ch({"tool_calls": [{"index": 0, "function": {"arguments": "and\": \"ls\"}"}}, {"index": 1, "id": "b", "type": "function", "function": {"name": "gui", "arguments": "{}"}}]}),
        ch({}, "tool_calls"), {"id": "r1", "object": "chat.completion.chunk", "created": 1, "model": "m", "choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12}}]


async def serve(r, w):
    head = await r.readuntil(b"\r\n\r\n")
    n = int([x for x in head.decode().lower().split("\r\n") if x.startswith("content-length")][0].split(":")[1])
    body = json.loads(await r.readexactly(n))
    kind = PLAN[min(len(HITS), len(PLAN) - 1)]
    HITS.append(kind)
    def hdr(code, ct): w.write(f"HTTP/1.1 {code} X\r\nContent-Type: {ct}\r\nConnection: close\r\n\r\n".encode())
    try:
        if kind == "treo":
            await asyncio.sleep(60)
        elif kind == "treo_giua":
            hdr(200, "text/event-stream"); w.write(sse(GOOD[0])[:-14]); await w.drain(); await asyncio.sleep(60)
        elif kind == "dut":
            hdr(200, "text/event-stream"); w.write(sse(*GOOD[:3])[:-14])
        elif kind == "429":
            hdr(429, "application/json"); w.write(b'{"error":{"message":"Rate limit exceeded"}}')
        elif kind == "cam_luong" and body.get("stream"):
            hdr(400, "application/json"); w.write(b'{"error":{"message":"stream not supported"}}')
        elif kind == "cam_luong":
            hdr(200, "application/json"); w.write(json.dumps({"id": "r2", "object": "chat.completion", "created": 1, "model": "m", "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "xong"}}]}).encode())
        else:
            hdr(200, "text/event-stream")
            for c in GOOD:
                w.write(sse(c)[:-14]); await w.drain(); await asyncio.sleep(1.2 if kind == "cham" else 0.01)
            w.write(b"data: [DONE]\n\n")
        await w.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        w.close()


async def main():
    srv = await asyncio.start_server(serve, "127.0.0.1", 8999)
    a = A.VAgent.__new__(A.VAgent)
    a.logger = logging.getLogger("t"); a.gui_base = None; a.calls = []
    async with openai.AsyncOpenAI(base_url="http://127.0.0.1:8999/v1", api_key="x", max_retries=0) as a.client:
        for plan, limit, want in [(["tot"], 20, "ok1"), (["cham"], 20, "ok1"), (["treo", "tot"], 20, "ok2"), (["treo_giua", "tot"], 20, "ok2"), (["treo", "treo", "tot"], 20, "ok3"),
                                  (["dut"], 20, "APIConnectionError"), (["429"], 20, "RateLimitError"), (["treo"], 5, "APITimeoutError"), (["cam_luong"], 20, "xong")]:
            PLAN[:] = plan; HITS.clear(); a.no_stream = False; t = time.time()
            try:
                r = await a.call(limit, model="m", messages=[{"role": "user", "content": "x"}])
                m = r.choices[0].message
                if want != "xong":
                    assert m.reasoning_content == "nghĩ" and [c.function.arguments for c in m.tool_calls] == ['{"command": "ls"}', "{}"] and r.usage.completion_tokens == 7 and r.id == "r1" and r.choices[0].finish_reason == "tool_calls"
                got = m.content if want == "xong" else f"ok{len(HITS)}"
            except openai.APIError as e:
                got = type(e).__name__
            print("ĐẠT" if got == want else "HỎNG", plan, got, f"{time.time() - t:.1f}s")
    srv.close()



def wait_test():
    """Sau 429 phải chờ quá giây 00 theo đồng hồ của gateway, và không chờ thừa quá 2 giây."""
    import httpx
    from datetime import datetime, timedelta, timezone
    from email.utils import format_datetime
    base = datetime(2026, 12, 26, 16, 0, 0, tzinfo=timezone.utc)
    for ms in range(3000, 60000, 130):      # giờ thật của gateway trong phút; header chỉ có tới giây
        d = format_datetime((base + timedelta(milliseconds=ms)).replace(microsecond=0), usegmt=True)
        e = openai.RateLimitError("x", response=httpx.Response(429, headers={"Date": d}, request=httpx.Request("POST", "http://x")), body=None)
        assert 60 < ms / 1000 + A.reset_in(e) < 62, (ms, A.reset_in(e))
    early = openai.RateLimitError("x", response=httpx.Response(429, headers={"Date": format_datetime(base, usegmt=True)}, request=httpx.Request("POST", "http://x")), body=None)
    assert A.reset_in(early) == 3
    none = openai.RateLimitError("x", response=httpx.Response(429, request=httpx.Request("POST", "http://x")), body=None)
    assert 2 < A.reset_in(none) < 60
    print("ĐẠT chờ sau 429")


wait_test()
asyncio.run(main())
