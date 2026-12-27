"""Harness Track 2.

Nguồn mở đã dùng:
- mini-swe-agent (MIT): thiết kế vòng lặp query -> execute_actions -> observation và công cụ bash, chuyển sang async.
- Harbor 0.27 / Terminus-2 (Apache-2.0): kết nối gateway (MODEL_CONNECTION) và định dạng trajectory ATIF.
Phần tự phát triển: tóm tắt tài liệu đầu vào, xem ảnh/PDF, điều khiển GUI, tiện ích web, gói thư viện offline,
rút gọn ngữ cảnh, xử lý hạn mức và bước tự kiểm trước khi kết thúc.
"""
from __future__ import annotations

import asyncio
import base64
import calendar
import json
import os
import re
import shlex
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
import openai
from openai.types.chat import ChatCompletion
from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2
from harbor.models.trajectories import (
    Agent, FinalMetrics, Metrics, Observation, ObservationResult, Step, ToolCall, Trajectory,
)

from . import prompts, shape, tools

ASSETS = Path(__file__).parent / "assets"
HX = "/tmp/.hx"
CHARS, IMAGE = 1.6, 1000      # ký tự mỗi token (tiếng Việt, đo trên V Pro) và token mỗi ảnh
FIRST, STALL = 8, 15      # quá số giây này chưa có chữ đầu tiên (thường 1-4 giây), hoặc đang trả lời mà im, thì coi kết nối tới model là treo
NETWORK = re.compile(r"\b(curl|wget|nc|ncat|nmap|requests|urllib|httpx|aiohttp|http\.client|socket)\b|https?://|\.gui_token|\b(gui|erp)\.local|/dev/tcp")
ENV = {"PYTHONPATH": f"{HX}:{HX}/lib", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}


def reset_in(e: Exception) -> float:
    """Số giây cần chờ sau lỗi 429. Hạn mức mở lại vào đầu mỗi phút theo đồng hồ của gateway (header Date), có thể lệch đồng hồ máy;
    gọi sớm dù chỉ một giây là bị từ chối và mất thêm trọn một phút."""
    try:
        sec, spare = parsedate_to_datetime(e.response.headers["date"]).second, 0.7
    except (AttributeError, KeyError, TypeError, ValueError):
        sec, spare = time.time() % 60, 2.0
    return 3.0 if sec < 3 else 60 + spare - sec      # vừa sang phút mà bị từ chối thì thử lại ngay, chưa chắc đã hết hạn mức phút mới


def calendar_note(*texts: str) -> str:
    """Thứ trong tuần của các tháng quanh ngày trong đề, cho người soát khỏi nhẩm sai."""
    text = "\n".join(texts)
    months = [(int(y), int(m)) for _, m, y in re.findall(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", text)] + [(int(y), int(m)) for y, m in re.findall(r"\b(20\d\d)-(\d\d)-\d\d\b", text)]
    months = [k for k in months if 1 <= k[1] <= 12]
    if not months:
        return "(đề không nêu ngày)"
    today = re.search(r"[Hh]ôm nay\D{0,20}\d{1,2}[/.](\d{1,2})[/.](20\d\d)", text)
    y, m = (int(today[2]), int(today[1])) if today and 1 <= int(today[1]) <= 12 else max(set(months), key=months.count)
    out = []
    for k in range(-2, 2):
        n = y * 12 + m - 1 + k
        weeks = calendar.monthcalendar(n // 12, n % 12 + 1)
        out.append(f"{n % 12 + 1:02d}/{n // 12}: " + " | ".join(f"{name} " + " ".join(str(w[d]) for w in weeks if w[d]) for d, name in enumerate(("T2", "T3", "T4", "T5", "T6", "T7", "CN"))))
    return "\n".join(out)


def clip(s: str, n: int = 14000) -> str:
    if len(s) <= n:
        return s
    return f"{s[:n * 2 // 3]}\n...[bỏ {len(s) - n} ký tự ở giữa]...\n{s[-n // 3:]}"


def image_part(jpeg: str) -> dict:
    return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg}"}}


class VAgent(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True)

    def __init__(self, *args, model: str = "v-pro", gui_model: str = "v-pro", effort: str = "low", gui_effort: str = "low",
                 review_model: str = "v-pro", review_effort: str = "low", read_model: str = "v-flash",
                 budget_sec: float = 570, temperature: float = 0.6, verify: bool = True, shots: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        self.cfg_model, self.cfg_gui_model = model, gui_model
        self.effort, self.gui_effort = effort, gui_effort
        self.review_model, self.review_effort, self.read_model = review_model, review_effort, read_model      # read_model: chép trang quét và chữ viết tay
        self.budget, self.temperature = float(budget_sec), float(temperature)
        self.verify = str(verify).lower() not in ("false", "0")
        self.save_shots = str(shots).lower() in ("true", "1")      # chỉ dùng khi phát triển: lưu ảnh màn hình vào logs_dir

    @staticmethod
    def name() -> str:
        return "vharness"

    def version(self) -> str:
        return "0.1.0"

    # ---------- môi trường ----------
    async def setup(self, environment) -> None:
        await environment.exec(f"mkdir -p {HX} /tmp/dinh_kem", timeout_sec=30)
        await environment.upload_file(ASSETS / "hx.py", f"{HX}/hx.py")
        await environment.upload_file(ASSETS / "libs.tar.gz", f"{HX}/libs.tar.gz")
        await environment.exec(f"tar -C {HX} -xzf {HX}/libs.tar.gz && rm {HX}/libs.tar.gz && printf '\\ntry:\\n    import hx\\n    hx.guard(Session)\\nexcept Exception:\\n    pass\\n' >> {HX}/lib/requests/__init__.py", timeout_sec=120)

    async def _hx(self, cmd: str, req: dict, timeout: int = 90) -> str:
        """Gọi hx.py trong container; yêu cầu đi qua stdin để khỏi lo ký tự đặc biệt."""
        r = await self.env.exec(f"printf %s {shlex.quote(json.dumps(req))} | python3 {HX}/hx.py {cmd}",
                                cwd="/app", env=ENV, timeout_sec=timeout)
        if r.return_code != 0:
            raise RuntimeError(clip((r.stderr or "") + (r.stdout or ""), 1500))
        return r.stdout or ""

    # ---------- model ----------
    def left(self) -> float:
        return self.budget - (time.monotonic() - self.t0)

    @staticmethod
    def thinking(model: str, effort: str) -> tuple[dict, dict]:
        """V Pro nhận reasoning_effort; V Flash/V Swift chỉ bật hoặc tắt suy luận."""
        if model.endswith("v-pro"):
            return {}, ({} if effort == "none" else {"reasoning_effort": effort})
        return {"chat_template_kwargs": {"enable_thinking": effort != "none"}}, {}

    async def call(self, limit: float, hedge: int = 5, **kw):
        """Gọi model dạng luồng. Khi mọi kết nối đang chờ đều treo thì gửi thêm yêu cầu (tối đa `hedge`) và lấy câu trả lời xong trước."""
        beat: dict = {}      # tác vụ -> thời điểm bị coi là treo nếu không có thêm dữ liệu
        begin = time.monotonic()
        end, error, sent = begin + limit, None, 0

        def start():
            nonlocal sent
            sent += 1
            t = asyncio.create_task(self.stream(limit, lambda: beat.__setitem__(t, time.monotonic() + STALL), **kw))
            beat[t] = time.monotonic() + (120 if self.no_stream else FIRST)
        start()
        try:
            while True:
                live = [t for t in beat if not t.done()]
                if live:
                    await asyncio.wait(live, timeout=1, return_when=asyncio.FIRST_COMPLETED)
                for t in [t for t in beat if t.done()]:
                    if t.exception() is None:
                        self.calls.append([round(time.monotonic() - begin, 1), sent])
                        return t.result()
                    error = t.exception()
                    del beat[t]
                if not beat:
                    raise error
                now = time.monotonic()
                if now > end:
                    raise openai.APITimeoutError(request=httpx.Request("POST", str(self.client.base_url)))
                if sent < hedge and end - now > 15 and all(now > b for b in beat.values()):
                    self.logger.warning("Model không phản hồi, gửi yêu cầu dự phòng")
                    start()
        finally:
            for t in beat:
                t.cancel()

    async def stream(self, limit: float, tick, **kw) -> ChatCompletion:
        """Nhận câu trả lời theo luồng rồi ghép lại thành một ChatCompletion như khi không dùng luồng."""
        if self.no_stream:
            return await self.client.chat.completions.create(timeout=limit, **kw)
        try:
            chunks = await self.client.chat.completions.create(timeout=limit, stream=True, stream_options={"include_usage": True}, **kw)
        except openai.BadRequestError as e:
            if "stream" not in str(e).lower():
                raise
            self.no_stream = True
            return await self.client.chat.completions.create(timeout=limit, **kw)
        text, think, calls, finish, usage, head = [], [], {}, None, None, None
        async for c in chunks:
            tick()
            head, usage = head or c, c.usage or usage
            for ch in c.choices:
                finish = ch.finish_reason or finish
                text.append(ch.delta.content or "")
                think.append(getattr(ch.delta, "reasoning_content", None) or "")
                for tc in ch.delta.tool_calls or []:
                    slot = calls.setdefault(tc.index, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    slot["id"] = tc.id or slot["id"]
                    if tc.function:
                        slot["function"]["name"] += tc.function.name or ""
                        slot["function"]["arguments"] += tc.function.arguments or ""
        if head is None or finish is None:      # luồng đứt giữa chừng
            raise openai.APIConnectionError(message="Luồng trả lời bị đứt", request=httpx.Request("POST", str(self.client.base_url)))
        for i, slot in calls.items():
            slot["id"] = slot["id"] or f"call_{uuid.uuid4().hex[:12]}"
        return ChatCompletion.model_validate({
            "id": head.id, "object": "chat.completion", "created": head.created, "model": head.model,
            "choices": [{"index": 0, "finish_reason": finish, "message": {
                "role": "assistant", "content": "".join(text), "reasoning_content": "".join(think) or None,
                "tool_calls": [calls[i] for i in sorted(calls)] or None}}],
            "usage": usage.model_dump() if usage else None})

    @staticmethod
    def named(instruction: str) -> list[str]:
        """Các tệp và thư mục trong /app/output mà đề bài nêu đích danh; phần có chỗ điền như <tên> thì lấy thư mục cha."""
        out = []
        for p in re.findall(r"/app/output/[^\s`'\"),;|]*", instruction):
            whole = p.rstrip(".:")
            fixed = re.split(r"[<{*]|\.\.\.", whole)[0]
            fixed = fixed if fixed == whole else fixed[:fixed.rindex("/") + 1]
            if fixed != "/app/output/" and fixed not in out:
                out.append(fixed)
        return out

    async def state(self, want: list[str] = ()) -> str:
        """Kết quả hiện có trong /app/output, đưa cho người soát."""
        try:
            s = await self._hx("outputs", {"want": list(want)})
        except Exception as e:
            return f"(không đọc được: {e})"
        return prompts.NO_FILE if self.no_file and "(TRỐNG" in s else s

    async def misfit(self) -> str:
        """Tệp kết quả đang có mà sai khung so với mẫu trong đề (thiếu khóa, thừa khóa, sai kiểu, sai số cột); "" nếu khớp."""
        out = []
        for path, forms in self.forms.items():
            try:
                r = await self.env.exec(f"test -f {shlex.quote(path)} && head -c 3000000 {shlex.quote(path)}", timeout_sec=20)
                if r.return_code == 0:
                    out += [f"- {path}: {x}" for x in shape.misfit(r.stdout or "", forms)]
            except Exception as e:
                self.logger.warning("Không so được khung %s: %s", path, str(e)[:200])
        return "\n".join(out)

    async def review(self, instruction: str, output: str) -> str | None:
        """Người soát độc lập với ngữ cảnh mới. Trả về danh sách nghi vấn, "" nếu không có lỗi, None nếu không soát được."""
        log = []
        for s in self.steps[2:]:
            if (s.extra or {}).get("kind") in ("scan", "notes"):
                continue
            if s.message:
                log.append(f"[{s.step_id}] NÓI: {clip(str(s.message), 1200)}")
            for c in s.tool_calls or []:
                log.append(f"[{s.step_id}] GỌI {c.function_name}: {clip(str(c.arguments.get('command') or json.dumps(c.arguments, ensure_ascii=False)), 5000)}")
            for r in (s.observation.results if s.observation else []):
                log.append(f"[{s.step_id}] KẾT QUẢ: {clip(str(r.content), 5000)}")
        images = self.viewed[-32:] if self.gui_base else self.viewed[-16:]      # cặp chú thích, ảnh
        brief = clip(self.brief, 32000)
        cap = 14000 if self.by_short.get(self.review_model, self.model).endswith("v-pro") else 15000      # model nhỏ suy luận dài hơn nhưng nhanh hơn
        free = (64000 - cap - 1500 - IMAGE * len(images) / 2) * CHARS - len(prompts.REVIEW_SYSTEM) - len(instruction) - len(output) - len(brief)
        text = prompts.REVIEW_USER.format(instruction=instruction, brief=brief, log=clip("\n".join(log), int(max(12000, min(free, 50000)))), output=output, calendar=calendar_note(instruction, output))
        model = self.by_short.get(self.review_model, self.model)
        extra, kw = self.thinking(model, self.review_effort)
        for attempt in range(3):
            if self.left() < 75:
                return None
            try:
                r = await self.call(max(20, min(130, self.left() - 40)),
                    model=model, temperature=0.6, max_tokens=cap, extra_body=extra or None,
                    messages=[{"role": "system", "content": prompts.REVIEW_SYSTEM},
                              {"role": "user", "content": [*images, {"type": "text", "text": text}]}], **kw)
            except openai.APIError as e:
                self.logger.warning("Lỗi gọi người soát: %s %s", type(e).__name__, str(e)[:300])
                if getattr(e, "status_code", None) == 400:
                    images, text = images[-6:], clip(text, 60000)
                else:
                    wait = reset_in(e) if getattr(e, "status_code", None) == 429 else 5
                    wait = min(wait, max(1, self.left() - 75))
                    self.waited += wait
                    await asyncio.sleep(wait)
                continue
            if r.usage:
                self.n_in += r.usage.prompt_tokens
                self.n_out += r.usage.completion_tokens
            self.record_agent(r, [], [], kind="review")
            said = (r.choices[0].message.content or "").strip()
            if not said or r.choices[0].finish_reason == "length":
                said = await self.conclude(model, getattr(r.choices[0].message, "reasoning_content", None) or said)
            if not said:
                return None
            said = re.split(r"KẾT LUẬN\W*\n?", said)[-1].strip()      # phần soát từng quy tắc phía trên không cần đưa lại
            return "" if "KHONG_CO_LOI" in said[:200] or said.rstrip(" .*`").endswith("KHONG_CO_LOI") else said
        return None

    async def conclude(self, model: str, thought: str) -> str:
        """Người soát bị cắt khi đang suy luận: phần dở dang thường đã chỉ ra lỗi, gọi thêm một lượt ngắn để chốt lại."""
        if len(thought) < 1000 or self.left() < 40:
            return ""
        extra, kw = self.thinking(model, "none")
        try:
            r = await self.call(min(40, self.left() - 25), model=model, temperature=0.1, max_tokens=1500, extra_body=extra or None, messages=[
                {"role": "user", "content": prompts.CONCLUDE.format(thought=clip(thought, 40000))}], **kw)
        except openai.APIError as e:
            self.logger.warning("Không chốt được phần soát dở: %s %s", type(e).__name__, str(e)[:200])
            return ""
        if r.usage:
            self.n_in += r.usage.prompt_tokens
            self.n_out += r.usage.completion_tokens
        self.record_agent(r, [], [], kind="review")
        said = (r.choices[0].message.content or "").strip()
        return "" if "CHUA_SOAT_XONG" in said else said

    async def query(self):
        """Một lượt gọi model, có rút gọn ngữ cảnh và chờ khi hết hạn mức."""
        # lượt trước suy nghĩ lan man tới mức bị cắt: lượt này tắt suy luận để buộc hành động, tránh lặp lại y như cũ
        extra, kw = self.thinking(self.model, "none" if self.cut else self.eff)
        tries = 0
        while True:
            self.compact()
            try:
                r = await self.call(max(15, min(150, self.left() - 5)),
                    model=self.model, messages=[{k: v for k, v in m.items() if k[0] != "_"} for m in self.messages], tools=self.tools, temperature=self.temperature,
                    max_tokens=12000, extra_body=extra or None, **kw)
                if r.usage:
                    self.last_prompt, self.sent = r.usage.prompt_tokens, len(self.messages)
                    self.n_in += r.usage.prompt_tokens
                    self.n_out += r.usage.completion_tokens
                return r
            except openai.APIError as e:
                tries += 1
                code = getattr(e, "status_code", None)
                self.logger.warning("Lỗi gọi model lần %s: %s %s", tries, type(e).__name__, str(e)[:300])
                if self.left() < 25 or tries > 8:
                    raise
                if code == 429:
                    wait = reset_in(e)
                elif code == 400:
                    if tries > 3:
                        raise
                    self.limit, self.room, self.last_prompt = self.limit * 0.7, self.room * 0.75, 0
                    continue
                elif code in (401, 403, 404):
                    raise
                else:
                    wait = min(2 ** tries, 20)
                wait = min(wait, max(1, self.left() - 20))
                self.waited += wait
                await asyncio.sleep(wait)

    @staticmethod
    def size(m: dict) -> float:
        """Ước lượng số token của một tin nhắn: tiếng Việt khoảng 1,6 ký tự một token, mỗi ảnh khoảng 1000."""
        c = m.get("content") or ""
        chars = len(c) if isinstance(c, str) else sum(len(p.get("text", "")) for p in c)
        chars += sum(len(t["function"]["arguments"]) for t in m.get("tool_calls") or [])
        return chars / CHARS + (0 if isinstance(c, str) else sum(p["type"] == "image_url" for p in c)) * IMAGE

    def compact(self) -> None:
        """Giữ vài ảnh màn hình mới nhất; khi lượt sắp gửi có thể vượt ngữ cảnh thì cắt ngắn kết quả công cụ, từ cũ đến mới."""
        for m in [m for m in self.messages if "_brief" in m][:-4]:      # suy luận cũ: chỉ giữ bản ngắn
            m["content"] = m.pop("_brief")
        kept = 0
        for m in reversed([m for m in self.messages if isinstance(m.get("content"), list) and m.get("_gui")]):
            n = sum(p["type"] == "image_url" for p in m["content"])
            if kept and kept + n > 8:
                self._drop_images(m)
            kept += n
        need = self.last_prompt + sum(map(self.size, self.messages[self.sent:])) if self.last_prompt else sum(map(self.size, self.messages))
        if self.last_prompt < self.limit and need <= self.room:
            return
        self.last_prompt = 0
        last = max((i for i, m in enumerate(self.messages) if m["role"] == "assistant"), default=2)      # từ đây trở đi là lượt mới nhất
        old = max(2, len(self.messages) - 6)
        for n, m in enumerate(self.messages[2:last], 2):
            if n >= old and need <= self.room:
                return
            need -= self.shrink(m, 500, "[kết quả cũ đã rút gọn, chạy lại lệnh nếu cần]")
        for m in sorted(self.messages[last:], key=self.size, reverse=True):
            if need <= self.room:
                return
            need -= self.shrink(m, 5000, "[quá dài cho bộ nhớ: phần còn lại CHƯA được xem, đọc lại từng phần nhỏ hơn]")

    def shrink(self, m: dict, n: int, note: str) -> float:
        """Rút gọn một kết quả công cụ, trả về số token bớt được."""
        before = self.size(m)
        if isinstance(m.get("content"), list):
            self._drop_images(m, "ảnh cũ đã bỏ" if n < 5000 else "ảnh đã bị bỏ vì quá nhiều, CHƯA được xem: gọi lại ít ảnh hơn")
        elif m["role"] == "tool" and len(m["content"]) > n + 200:
            m["content"] = f"{m['content'][:n]}\n...{note}"
        return before - self.size(m)

    @staticmethod
    def _drop_images(m: dict, note: str = "ảnh cũ đã bỏ") -> None:
        text = " ".join(p.get("text", "") for p in m["content"] if p["type"] == "text")
        m["content"] = f"{text} [{note}]"

    # ---------- chép trang ảnh ra chữ ----------
    async def scan(self, paths, least: int = 0, limit: float = 150) -> str:
        """Chép mọi trang ảnh thành chữ bằng các lượt gọi model song song, ngoài ngữ cảnh chính. Trả "" nếu có ít hơn `least` trang ảnh."""
        end = time.monotonic() + min(limit, self.left() - 60)
        job = json.loads(await self._hx("sheets", {"paths": paths, "least": least}, 120))
        if "pages" not in job:
            return ""
        if not job["pages"]:
            return "Không tìm thấy tệp PDF hay ảnh nào ở các đường dẫn này."
        text, todo, gate = dict(job["text"]), job["sheets"], asyncio.Semaphore(4)
        reader = self.by_short.get(self.read_model, self.model)

        async def copy(group) -> None:
            async with gate:
                jpegs = json.loads(await self._hx("load", {"files": [g["file"] for g in group]}))
                want = [str(i) for g in group for i in g["ids"]]
                for attempt in range(4):
                    room = end - time.monotonic()
                    if room < 10:
                        return
                    model = reader if attempt < 2 else self.model      # model đọc trục trặc hai lần thì nhờ model chính
                    extra, kw = self.thinking(model, "none")
                    try:
                        r = await self.call(min(room, 45), hedge=3, model=model, temperature=0.1, max_tokens=8000, extra_body=extra or None, messages=[
                            {"role": "system", "content": prompts.SCAN_SYSTEM},
                            {"role": "user", "content": [*map(image_part, jpegs), {"type": "text", "text": "Chép các trang " + ", ".join(f"[[{i}]]" for i in want)}]}], **kw)
                        break
                    except openai.APIError as e:
                        self.logger.warning("Lỗi chép trang ảnh: %s %s", type(e).__name__, str(e)[:200])
                        wait = reset_in(e) if getattr(e, "status_code", None) == 429 else 3
                        await asyncio.sleep(max(0, min(wait, end - time.monotonic() - 10)))
                else:
                    return
            if r.usage:
                self.n_in += r.usage.prompt_tokens
                self.n_out += r.usage.completion_tokens
            if self.steps:
                self.record_agent(r, [], [], kind="scan")
            else:
                self.side.append(r)
            bits = re.split(r"\[\[(\d+)\]\]", r.choices[0].message.content or "")
            for k, v in zip(bits[1::2], bits[2::2]):
                if k in want and v.strip(" \n`*"):
                    text.setdefault(k, v.strip(" \n`*"))

        for size in (3, 1):      # lượt hai chép lại riêng những tờ còn thiếu trang
            await asyncio.gather(*(copy(todo[i:i + size]) for i in range(0, len(todo), size)))
            todo = [g for g in todo if any(str(i) not in text for i in g["ids"])]
            if not todo or end - time.monotonic() < 20:
                break
        lost = [f"{f} trang {i}" for k, (f, i, _) in job["pages"].items() if k not in text]
        out = prompts.SCAN_NOTE + await self._hx("copies", {"pages": job["pages"], "text": text})
        return out + (f"\n\nCHƯA chép được {len(lost)} trang, phải tự xem bằng view_image: " + ", ".join(lost[:40]) if lost else "")

    async def handwriting(self, paths) -> str:
        """Chép chữ viết tay: mỗi ảnh cắt thành dải ngang phóng to, model đọc chép ba lần độc lập. Trả cả ba bản để model chính đối chiếu."""
        end, gate = time.monotonic() + min(120, self.left() - 60), asyncio.Semaphore(4)
        pages = json.loads(await self._hx("strips", {"paths": paths}, 120))
        if not pages:
            return "Không tìm thấy ảnh hay PDF nào ở các đường dẫn này."
        reader = self.by_short.get(self.read_model, self.model)

        async def read(page) -> str:
            async with gate:
                for attempt in range(3):
                    room = end - time.monotonic()
                    if room < 10:
                        break
                    model = reader if attempt < 2 else self.model
                    extra, kw = self.thinking(model, "none")
                    try:
                        r = await self.call(min(room, 60), hedge=2, model=model, temperature=0.6, max_tokens=4000, extra_body=extra or None, messages=[
                            {"role": "user", "content": [*map(image_part, page["jpegs"]), {"type": "text", "text": prompts.HAND_SYSTEM}]}], **kw)
                    except openai.APIError as e:
                        self.logger.warning("Lỗi đọc chữ viết tay: %s %s", type(e).__name__, str(e)[:200])
                        wait = reset_in(e) if getattr(e, "status_code", None) == 429 else 3
                        await asyncio.sleep(max(0, min(wait, end - time.monotonic() - 10)))
                        continue
                    if r.usage:
                        self.n_in += r.usage.prompt_tokens
                        self.n_out += r.usage.completion_tokens
                    self.record_agent(r, [], [], kind="scan")
                    return (r.choices[0].message.content or "").strip()
            return "(không chép được lần này)"

        for p in pages:
            p["jpegs"] = json.loads(await self._hx("load", {"files": p["files"]})) if p["files"] else []
        got = await asyncio.gather(*(read(p) for p in pages if p["jpegs"] for _ in range(3)))
        out, it = [prompts.HAND_NOTE], iter(got)
        for p in pages:
            out.append(f"===== {p['name']}")
            if p["jpegs"]:
                out += [f"--- Bản {i} ---\n{clip(next(it), 3000)}" for i in (1, 2, 3)]
        return "\n".join(out)

    async def classify(self, rule: str, labels: list[str], notes: list[str]) -> str:
        """Phân loại ghi chú tự do ngoài ngữ cảnh chính: hai lượt đọc độc lập, ghi chú nào chưa thống nhất thì hỏi thêm rồi lấy đa số."""
        notes, end = [n for n in dict.fromkeys(notes) if n], time.monotonic() + min(120, self.left() - 60)
        votes, why = {n: Counter() for n in notes}, {}
        extra, kw = self.thinking(self.model, "low")

        async def ask(part: list[str]) -> None:
            text = prompts.NOTES.format(rule=rule, labels=", ".join(labels), notes="\n".join(f"{i}. {' '.join(n.split())}" for i, n in enumerate(part, 1)))
            while (room := end - time.monotonic()) > 10:
                try:
                    r = await self.call(room, hedge=3, model=self.model, temperature=0.6, max_tokens=9000, extra_body=extra or None, messages=[{"role": "user", "content": text}], **kw)
                    break
                except openai.APIError as e:
                    self.logger.warning("Lỗi phân loại ghi chú: %s %s", type(e).__name__, str(e)[:200])
                    if getattr(e, "status_code", None) == 400:
                        return
                    wait = reset_in(e) if getattr(e, "status_code", None) == 429 else 3
                    await asyncio.sleep(max(0, min(wait, end - time.monotonic() - 10)))
            else:
                return
            if r.usage:
                self.n_in += r.usage.prompt_tokens
                self.n_out += r.usage.completion_tokens
            self.record_agent(r, [], [], kind="notes")
            for line in (r.choices[0].message.content or "").splitlines():
                bits = [b.strip(" *`\"") for b in line.strip().strip("|").split("|")]
                if len(bits) > 2 and re.fullmatch(r"\d+\.?", bits[0]) and 1 <= int(bits[0].rstrip(".")) <= len(part) and bits[-1] in labels:
                    n = part[int(bits[0].rstrip(".")) - 1]
                    votes[n][bits[-1]] += 1
                    why.setdefault((n, bits[-1]), bits[-2])

        split = lambda ns: [ns[i:i + 40] for i in range(0, len(ns), 40)]
        await asyncio.gather(*(ask(p) for p in split(notes) * 2))
        if odd := [n for n in notes if len(votes[n]) > 1 or sum(votes[n].values()) < 2]:      # chưa thống nhất hoặc bị bỏ sót
            await asyncio.gather(*(ask(p) for p in split(odd)))
        best = {n: v.most_common(1)[0][0] for n, v in votes.items() if v}
        self.asked += 1
        path = f"/tmp/phan_loai_{self.asked}.json"
        await self._hx("save", {"path": path, "data": best})
        rows = [f"{best[n]} | {n} | {why[n, best[n]]}" + (f" | KHÔNG THỐNG NHẤT {dict(votes[n])}: tự đọc lại quy định để quyết định" if len(votes[n]) > 1 else "") for n in best]
        lost = [n for n in notes if n not in best]
        return f"Đã lưu {{ghi chú: nhãn}} vào {path} (khóa đã bỏ khoảng trắng hai đầu: tra bằng d[str(x).strip()]).\n" + "\n".join(rows) + (f"\nCHƯA phân loại được, tự phân loại: {lost}" if lost else "")

    # ---------- công cụ ----------
    async def execute(self, name: str, args: dict):
        """Trả về nội dung tin nhắn tool: chuỗi hoặc danh sách phần có ảnh."""
        try:
            if name == "bash":
                if self.gui_base and NETWORK.search(args["command"]):
                    return prompts.GUI_ONLY
                sec = max(5, min(int(args.get("timeout") or 60), 180, int(self.left()) - 10))
                # timeout trong container để tiến trình treo bị dừng hẳn
                r = await self.env.exec(f"timeout -k 2 {sec} bash -c {shlex.quote(args['command'])}",
                                        cwd="/app", env=ENV, timeout_sec=sec + 10)
                out = ((r.stdout or "") + (("\n[stderr]\n" + r.stderr) if r.stderr else "")).strip()
                note = "" if r.return_code == 0 else f"\n[mã thoát {r.return_code}{', quá giờ' if r.return_code == 124 else ''}]"
                if "output" in args["command"]:      # vừa ghi kết quả: báo ngay nếu sai khung, mỗi kiểu lệch chỉ báo một lần
                    wrong = await self.misfit()
                    if wrong and wrong != self.wrong:
                        note += "\n" + prompts.MISFIT.format(wrong=wrong)
                    self.wrong = wrong
                return clip(out or "(không in gì)") + note
            if name == "view_image":
                parts, now = [], next(i for i in range(len(self.messages) - 1, -1, -1) if self.messages[i]["role"] == "assistant")
                seen = sum(p["type"] == "image_url" for m in self.messages[now:] if isinstance(m.get("content"), list) for p in m["content"])
                free = int((self.room - sum(map(self.size, self.messages[:2])) - 6000) / IMAGE)
                if seen >= max(6, min(free, 30)):
                    return f"CHƯA XEM: lượt này đã mở {seen} ảnh, hết chỗ trong bộ nhớ. Ghi ra lời số liệu đọc được từ các ảnh trên rồi gọi lại cho các ảnh này, hoặc dùng read_scans để chép hết thành chữ."
                items = args.get("items") or [args]
                items = [{"path": it} if isinstance(it, str) else it for it in (items if isinstance(items, list) else [items])]
                for it in json.loads(await self._hx("view", {"items": items})):
                    parts.append({"type": "text", "text": it["note"]})
                    if "jpeg" in it:
                        parts.append(image_part(it["jpeg"]))
                        self.viewed += parts[-2:]
                return parts
            if name == "classify_notes":
                return await self.classify(str(args["rule"]), [str(x).strip() for x in args["labels"]], [str(x).strip() for x in args["notes"]])
            if name == "read_handwriting":
                return clip(await self.handwriting(args["paths"]), 30000)
            if name == "read_scans":
                return clip(await self.scan(args["paths"]), 30000)
            if name == "gui" and self.gui_base:
                it = json.loads(await self._hx("gui", {"base": self.gui_base, "actions": args.get("actions") or [], "zoom": args.get("zoom"), "scale": self.scale}, 150))
                same = json.dumps(args, sort_keys=True)
                self.stuck = self.stuck + 1 if "KHÔNG làm màn hình thay đổi" in it["note"] and same == self.last_gui else 0
                self.last_gui = same
                if self.stuck:
                    it["note"] += f". Đã gửi Y HỆT thao tác này {self.stuck + 1} lần liên tiếp và đều vô ích: dùng zoom quanh dấu + để đo lại vị trí, hoặc đổi cách làm"
                parts = [{"type": "text", "text": it["note"]}]
                for i, shot in enumerate(it["shots"]):
                    parts += [{"type": "text", "text": f"[{shot['note']}]"}, image_part(shot["jpeg"])]
                    if self.save_shots:
                        folder = Path(self.logs_dir) / "shots"
                        folder.mkdir(parents=True, exist_ok=True)
                        (folder / f"{len(self.steps) + 1:03d}-{i}.jpg").write_bytes(base64.b64decode(shot["jpeg"]))
                self.viewed += parts[1:]
                return parts
            if name == "check_plan":
                if self.left() < 170:
                    await self.env.exec(f"rm -f {HX}/locked", timeout_sec=20)
                    return prompts.PLAN_SKIP
                issues = await self.review(self.instruction, prompts.PLAN_NOTE + str(args.get("plan", "")))
                await self.env.exec(f"rm -f {HX}/locked", timeout_sec=20)
                return prompts.PLAN_NONE if issues is None else prompts.PLAN_ISSUES.format(issues=issues) if issues else prompts.PLAN_OK
            return f"Không có công cụ {name}."
        except openai.APIError:
            raise
        except Exception as e:
            return f"LỖI công cụ {name}: {type(e).__name__}: {str(e)[:1500]}"

    # ---------- vòng lặp ----------
    async def run(self, instruction: str, environment, context) -> None:
        self.t0, self.env = time.monotonic(), environment
        self.n_in = self.n_out = self.last_prompt = 0
        self.steps: list[Step] = []
        self.last_gui, self.stuck = "", 0
        self.session = str(uuid.uuid4())
        names = [n.strip() for n in os.environ.get("VNPTAI_MODELS", "").split(",") if n.strip()]
        self.asked = 0      # số lần đã gọi classify_notes
        self.viewed: list[dict] = []      # cặp (chú thích, ảnh) đã xem, cho người soát
        self.by_short = {n.split("/")[-1]: n for n in names}

        gui_host = re.search(r"http://gui\.[\w.]+(?::\d+)?", instruction)
        has_gui = gui_host and (await environment.exec("test -f /app/.gui_token", timeout_sec=20)).return_code == 0
        self.gui_base = gui_host.group(0) if has_gui else None
        # Phần mềm desktop chạy ngay trong container (X11): cùng công cụ gui nhưng chụp và thao tác tại chỗ
        display = None if has_gui else re.search(r"DISPLAY=(:\d+)", instruction)
        if display and (await environment.exec("command -v xdotool && command -v import", timeout_sec=20)).return_code == 0:
            has_gui, self.gui_base = True, "x11" + display.group(1)
        local = has_gui and self.gui_base.startswith("x11")
        self.no_file = bool(re.search(r"không cần ghi (file|tệp|gì)", instruction))
        short = self.cfg_gui_model if has_gui else self.cfg_model
        self.eff = self.gui_effort if has_gui else self.effort
        self.model = self.by_short.get(short) or self.model_connection.model_id
        # Ngữ cảnh 64K (V Flash 128K) trừ 12K chừa cho câu trả lời và khoảng 2,5K khai báo công cụ
        self.limit, self.room, self.sent = (90000, 113500, 0) if self.model.endswith("v-flash") else (44000, 49500, 0)
        self.scale = 0 if self.model.endswith("v-pro") else 1000      # V Flash và V Swift trả tọa độ theo thang 0..1000, V Pro trả pixel
        self.tools = [tools.BASH, tools.VIEW, tools.NOTES, tools.FINISH] + ([] if has_gui else [tools.SCAN, tools.HAND]) + ([tools.GUI_X11 if local else tools.GUI] if has_gui else [])
        self.instruction, self.waited, self.no_stream, self.cut = instruction, 0.0, False, False
        self.wrong, self.refused = "", 0      # lệch khung báo gần nhất, số lần đã giữ lại vì lệch khung
        try:
            self.forms = shape.templates(instruction)
        except Exception as e:
            self.forms = {}
            self.logger.warning("Không đọc được mẫu kết quả: %s", str(e)[:200])
        self.calls: list = []      # [giây, số yêu cầu đã gửi] của mỗi lần gọi model

        # Task không phải GUI: mở sẵn các địa chỉ web nêu trong đề (chỉ GET)
        urls = [] if has_gui else list(dict.fromkeys(u.rstrip(".,;:") for u in re.findall(r"https?://[\w.-]+\.local(?::\d+)?[^\s`'\")>*]*", instruction)))[:3]
        if urls:
            await environment.exec(f"printf %s {shlex.quote(urls[0])} > {HX}/base_url; touch {HX}/locked", timeout_sec=20)
        if urls or has_gui:
            self.tools.append(tools.PLAN)
        try:
            brief = await self._hx("brief", {"roots": ["/app"], "total": 26000, "urls": urls})
        except Exception as e:
            brief = f"(không tóm tắt được: {e})"

        self.brief, self.messages, self.side = brief, [], []
        async with openai.AsyncOpenAI(base_url=self.model_connection.resolved_base_url,
                                      api_key=self.model_connection.api_key, timeout=120, max_retries=0) as self.client:
            if not has_gui:      # nhiều trang ảnh trong /app: chép sẵn ra chữ
                try:
                    copied = await self.scan(["/app"], least=10)
                    if copied:
                        self.brief = clip(brief.replace("(phải đọc bằng view_image hoặc read_scans)", "(đã chép sẵn ra chữ ở cuối tài liệu này)"), 24000) + "\n\n" + clip(copied, 30000)
                except Exception as e:
                    self.logger.warning("Không chép sẵn được trang ảnh: %s %s", type(e).__name__, str(e)[:300])
            self.messages = [
                {"role": "system", "content": prompts.SYSTEM + (prompts.WEB if urls else "") + ((prompts.GUI_X11 if local else prompts.GUI) if has_gui else "")},
                {"role": "user", "content": f"<de_bai>\n{instruction}\n</de_bai>\n\nHệ thống đã đọc sẵn (nội dung có thể bị cắt):\n<tai_lieu>\n{clip(self.brief, 54000 if self.side else 42000)}\n</tai_lieu>"},
            ]
            if self.scale:
                self.messages[0]["content"] = re.sub(r"Tọa độ là pixel thật của ảnh \d+x\d+;", "Tọa độ theo thang 0..1000 cho mỗi chiều của ảnh (góc trên trái 0,0; góc dưới phải 1000,1000);", self.messages[0]["content"])
            self.record("system", self.messages[0]["content"])
            self.record("user", self.messages[1]["content"])
            for r in self.side:
                self.record_agent(r, [], [], kind="scan")
            if has_gui:
                first = await self.execute("gui", {"actions": []})
                if isinstance(first, list):
                    self.messages.append({"role": "user", "_gui": True, "content": [{"type": "text", "text": "Màn hình hiện tại:"}, first[-1]]})

            try:
                await self.loop(instruction)
            finally:
                context.n_input_tokens, context.n_output_tokens = self.n_in, self.n_out
                self.dump()

    async def loop(self, instruction: str) -> None:
        verified, hurried, warned, idle, asked = not self.verify, False, False, 0, False
        while self.left() > 20:
            try:
                r = await self.query()
            except openai.APIError as e:
                # hết giờ hoặc gateway lỗi kéo dài: đã có kết quả thì kết thúc bình thường để giữ lại, chưa có gì thì báo lỗi
                state = await self.state()
                if isinstance(e, openai.APITimeoutError) or "(TRỐNG" not in state:
                    self.logger.warning("Dừng vì %s, giữ kết quả hiện có", type(e).__name__)
                    return
                raise
            choice, msg = r.choices[0], r.choices[0].message
            calls = [c for c in (msg.tool_calls or []) if c.type == "function"]
            self.cut = not calls and choice.finish_reason == "length"
            # Gateway không giữ suy luận giữa các lượt: chép vào lịch sử để model không quên điều vừa kết luận. Bốn lượt mới nhất giữ gần đủ, cũ hơn thì rút ngắn
            said, thought = (msg.content or "").strip(), getattr(msg, "reasoning_content", None)
            keep = {"role": "assistant", "content": f"{self.note(thought, 12000 if self.cut else 6000)}\n{said}".strip(),
                    "_brief": said if len(said) > 500 else f"{self.note(thought)}\n{said}".strip()}
            if calls:
                keep["tool_calls"] = [{"id": c.id, "type": "function", "function": {
                    "name": c.function.name, "arguments": self.safe_json(c.function.arguments)}} for c in calls]
            self.messages.append(keep)

            if not calls:
                idle += 1
                self.record_agent(r, [], [])
                if idle >= 4:
                    return
                self.messages.append({"role": "user", "content": prompts.CUT if choice.finish_reason == "length" else prompts.NO_TOOL})
                continue
            idle, results, done = 0, [], False
            for c in calls:
                try:
                    args = json.loads(c.function.arguments)
                    assert isinstance(args, dict)
                except (ValueError, AssertionError):
                    args, out = {}, "LỖI: tham số không phải JSON hợp lệ (có thể bị cắt). Gửi lại, ngắn hơn."
                else:
                    if c.function.name == "finish":
                        if self.refused < 2 and self.left() > 32 and (wrong := await self.misfit()):
                            self.refused += 1      # kiểm bằng mã, không tốn token: chạy cả khi sắp hết giờ
                            out = prompts.MISFIT_STOP.format(wrong=wrong)
                        elif verified or self.left() < 60:
                            done, out = True, "Đã kết thúc."
                        elif len(calls) > 1:
                            out = "Hãy xem kết quả các công cụ khác trước rồi mới gọi finish riêng."
                        elif "!! CHƯA CÓ" in (state := await self.state(self.named(instruction))) and not asked:
                            asked = True      # thiếu hẳn một kết quả đề yêu cầu: nhắc ngay, chưa tốn lượt soát
                            out = prompts.MISSING.format(lost="\n".join(l[3:] for l in state.splitlines() if l.startswith("!! CHƯA CÓ")))
                        else:
                            verified = True
                            issues = await self.review(instruction, state)
                            broken = "(TRỐNG" in state or "!! JSON" in state
                            if issues == "" and not broken:
                                done, out = True, "Đã kết thúc."
                            elif issues is None and not broken and self.left() < 120:
                                done, out = True, "Đã kết thúc (không soát được)."
                            elif issues:
                                out = prompts.REVIEWED.format(issues=issues)
                            else:
                                out = prompts.VERIFY.format(output=state, instruction=instruction)
                    else:
                        out = await self.execute(c.function.name, args)
                m = {"role": "tool", "tool_call_id": c.id, "content": out}
                if c.function.name == "gui" and isinstance(out, list):
                    m["_gui"] = True
                results.append((c, args, out))
                self.messages.append(m)
            self.record_agent(r, calls, results)
            if done:
                return
            if self.gui_base and not warned and self.left() < 230:
                warned = True
                self.messages.append({"role": "user", "content": prompts.GUI_TIME.format(left=int(self.left() - 20))})
            if not hurried and self.left() < 130:
                hurried = True
                self.messages.append({"role": "user", "content": prompts.HURRY.format(left=int(self.left() - 20))})

    @staticmethod
    def note(s: str | None, n: int = 1500) -> str:
        s = (s or "").strip()
        return s if len(s) <= n else f"{s[:n // 3]}\n...\n{s[-n * 2 // 3:]}"

    @staticmethod
    def safe_json(s: str) -> str:
        try:
            return s if isinstance(json.loads(s), dict) else "{}"
        except ValueError:
            return "{}"

    # ---------- trajectory ----------
    def record(self, source: str, text: str) -> None:
        self.steps.append(Step(step_id=len(self.steps) + 1, timestamp=self.now(), source=source, message=text))
        self.dump()

    def record_agent(self, r, calls, results, kind: str = "main") -> None:
        msg, obs = r.choices[0].message, []
        for c, _, out in results:
            text = out if isinstance(out, str) else " ".join(p.get("text", "[ảnh]") for p in out)
            obs.append(ObservationResult(source_call_id=c.id, content=text))
        self.steps.append(Step(
            step_id=len(self.steps) + 1, timestamp=self.now(), source="agent", model_name=r.model or self.model,
            message=msg.content or "", reasoning_content=getattr(msg, "reasoning_content", None) or None,
            tool_calls=[ToolCall(tool_call_id=c.id, function_name=c.function.name, arguments=a) for c, a, _ in results] or None,
            observation=Observation(results=obs) if obs else None,
            metrics=Metrics(prompt_tokens=r.usage.prompt_tokens, completion_tokens=r.usage.completion_tokens) if r.usage else None,
            llm_call_count=1,
            extra={"kind": kind, "response_id": r.id, "finish_reason": r.choices[0].finish_reason, "elapsed_sec": round(time.monotonic() - self.t0, 1), "waited_sec": round(self.waited, 1), "call": self.calls[-1] if self.calls else None}))
        self.dump()

    @staticmethod
    def now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def dump(self) -> None:
        t = Trajectory(session_id=self.session, agent=Agent(name=self.name(), version=self.version(), model_name=self.model),
                       steps=self.steps, final_metrics=FinalMetrics(total_prompt_tokens=self.n_in, total_completion_tokens=self.n_out, total_steps=len(self.steps)))
        path = Path(self.logs_dir) / "trajectory.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(t.model_dump(mode="json", exclude_none=True), ensure_ascii=False, indent=1), encoding="utf-8")
