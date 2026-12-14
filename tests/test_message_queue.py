"""One message at a time, in arrival order (Fazal, 2026-12-14).

Two members addressing Kristy in the same breath used to interleave: one got an
answer while the other got the "Paimon ate my thoughts" fallback. These tests
pin the queue that fixes it - one request at a time, arrival order kept, nothing
dropped - and the history snapshot that stops a line recorded mid-read from
killing a reply.
"""
import os
os.environ.setdefault('DISCORD_TOKEN', 'test')
os.environ.setdefault('GEMINI_API_KEY', 'test')
import asyncio
import unittest
from collections import deque
from types import SimpleNamespace as S
from unittest.mock import patch

import bot as bot_mod
from message_queue import MessageQueue


def msg(channel_id=1, text='hi'):
    return S(channel=S(id=channel_id), author=S(id=1, display_name='Fazal'), content=text)


class MessageQueueUnit(unittest.IsolatedAsyncioTestCase):
    async def test_one_at_a_time_in_arrival_order(self):
        q = MessageQueue(slow_wait=0.05)
        order, overlaps = [], []
        running = 0

        async def handler(n):
            nonlocal running
            running += 1
            if running > 1:
                overlaps.append(n)
            order.append(n)
            await asyncio.sleep(0.02)
            running -= 1

        await asyncio.gather(*(q.run(1, handler, n) for n in range(5)))
        self.assertEqual(order, [0, 1, 2, 3, 4])
        self.assertEqual(overlaps, [])
        self.assertEqual(q.handled, 5)

    async def test_a_failing_message_does_not_block_the_queue(self):
        q = MessageQueue()
        ran = []

        async def boom():
            raise RuntimeError("bad reply")

        async def ok():
            ran.append(1)

        with self.assertRaises(RuntimeError):
            await q.run(1, boom)
        await q.run(1, ok)
        self.assertEqual(ran, [1])
        self.assertFalse(q.busy)

    async def test_waits_are_measured(self):
        q = MessageQueue(slow_wait=0.01)

        async def slow():
            await asyncio.sleep(0.05)

        await asyncio.gather(q.run(1, slow), q.run(1, slow))
        self.assertGreater(q.longest_wait, 0.02)


class OnMessageGoesThroughTheQueue(unittest.IsolatedAsyncioTestCase):
    async def _run_two(self, channels):
        seen, overlaps = [], []
        running = 0

        async def fake_handle(message):
            nonlocal running
            running += 1
            if running > 1:
                overlaps.append(message.content)
            seen.append(message.content)
            await asyncio.sleep(0.02)
            running -= 1

        with patch.object(bot_mod, "_handle_message", fake_handle):
            await asyncio.gather(*(bot_mod.on_message(msg(ch, text))
                                   for ch, text in channels))
        return seen, overlaps

    async def test_same_channel_same_breath_is_serialized(self):
        seen, overlaps = await self._run_two([(1, "first"), (1, "second")])
        self.assertEqual(seen, ["first", "second"])
        self.assertEqual(overlaps, [])

    async def test_different_channels_also_take_turns(self):
        # per-channel locking let two channels hit the brain at the same moment -
        # the lag he reported under load. One queue means one request, anywhere.
        seen, overlaps = await self._run_two([(10, "a"), (20, "b")])
        self.assertEqual(seen, ["a", "b"])
        self.assertEqual(overlaps, [])

    async def test_a_reply_error_does_not_wedge_the_bot(self):
        calls = []

        async def fake_handle(message):
            calls.append(message.content)
            if message.content == "boom":
                raise RuntimeError("gemini 400")

        with patch.object(bot_mod, "_handle_message", fake_handle):
            with self.assertRaises(RuntimeError):
                await bot_mod.on_message(msg(1, "boom"))
            await bot_mod.on_message(msg(1, "next"))
        self.assertEqual(calls, ["boom", "next"])
        self.assertFalse(bot_mod._message_queue.busy)


class HistorySnapshot(unittest.TestCase):
    def test_a_line_recorded_mid_read_breaks_the_live_deque_but_not_the_snapshot(self):
        channel = 987654321
        bot_mod.history[channel] = deque(maxlen=20)
        self.addCleanup(bot_mod.history.pop, channel, None)
        for i in range(5):
            bot_mod.record_message(channel, "A", 1, f"line {i}")

        # the bug: another member's line lands while the brain is reading
        with self.assertRaises(RuntimeError):
            for _line in bot_mod.history[channel]:
                bot_mod.record_message(channel, "B", 2, "second member")

        # the fix: reads go through a point-in-time copy
        seen = []
        for line in bot_mod.history_snapshot(channel):
            seen.append(line)
            bot_mod.record_message(channel, "B", 2, "another line")
        self.assertTrue(seen)


if __name__ == "__main__":
    unittest.main()
