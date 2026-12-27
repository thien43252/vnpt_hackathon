"""Agent không gọi model, chỉ để thử batch.py: dựng môi trường như thật rồi ngồi chờ vài giây."""
import asyncio

from vharness.agent import VAgent


class IdleAgent(VAgent):
    async def run(self, instruction, environment, context):
        await asyncio.sleep(12)
