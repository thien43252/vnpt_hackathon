"""VAgent chạy dưới giới hạn của vòng 2, giả lập ngay trên máy: mỗi task 30 yêu cầu/phút, 5 yêu cầu cùng lúc,
token/phút V Flash 120K, V Swift 100K, V Pro 80K, tổng 300K; vượt thì trả lỗi 429 như gateway.
Thời gian chờ do hạn mức phút của key dùng chung cho nhiều task (429 thật) không tính vào 570 giây, vì vòng 2 mỗi task có hạn mức riêng.
Chỉ dùng khi phát triển."""
import time
from collections import Counter

import httpx
import openai

from vharness.agent import VAgent, reset_in

TPM = {"v-flash": 120_000, "v-swift": 100_000, "v-pro": 80_000}


class SimAgent(VAgent):
    paid = until = 0.0      # số giây được trả lại, mốc phút đã trả lại tới

    def left(self):
        return super().left() + self.paid

    async def stream(self, limit, tick, **kw):
        s = self.__dict__.setdefault("sim", {"n": Counter(), "t": Counter(), "live": 0, "hit": 0})
        m, k = int(time.time() // 60), kw["model"].split("/")[-1]
        why = "RPM" if s["n"][m] >= 30 else "đồng thời" if s["live"] >= 5 else "TPM " + k if s["t"][m, k] >= TPM[k] else "TPM tổng" if s["t"][m, ""] >= 300_000 else ""
        s["n"][m] += 1
        if why:
            s["hit"] += 1
            self.logger.warning("GIẢ LẬP 429: %s", why)
            raise openai.RateLimitError("giả lập: vượt " + why, response=httpx.Response(429, request=httpx.Request("POST", "http://sim")), body=None)
        s["live"] += 1
        try:
            r = await super().stream(limit, tick, **kw)
        except openai.RateLimitError as e:
            now = time.time()
            end = now + reset_in(e)
            self.paid += max(0, end - max(now, self.until))
            self.until = max(self.until, end)
            self.logger.warning("429 thật lúc %s, đã trả lại %.0f giây", time.strftime("%H:%M:%S"), self.paid)
            raise
        finally:
            s["live"] -= 1
        if r.usage:
            now = int(time.time() // 60)
            n = r.usage.prompt_tokens + r.usage.completion_tokens
            s["t"][now, k] += n
            s["t"][now, ""] += n
        return r
