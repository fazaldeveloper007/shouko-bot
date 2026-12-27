"""The voice path knows the time, and knows it again when the hour moves on.

A Live session takes its system instruction once, at setup, and a VC can run for
hours, so the setup line alone would go stale. These tests pin both halves: the
clock is in the setup instruction of every voice path, and a later turn gets a
short refresh only when the hour or the part of the day has actually changed.
"""
import asyncio
import base64
import types
import unittest
from unittest.mock import AsyncMock, patch

from test_voice_live import Socket
from voice_live import clocknote
from voice_live.duplex_protocol import DuplexFlow, DuplexTurn
from voice_live.group_runtime import GroupTurn


class NoteTests(unittest.TestCase):
    def test_setup_line_names_the_clock_and_the_part_of_the_day(self):
        line = clocknote.setup_line()
        self.assertIn('IST', line)
        self.assertIn('in India right now', line)
        self.assertTrue(any(b in line for b in ('subah', 'dopahar', 'shaam', 'raat')), line)

    def test_turn_note_is_short_bracketed_and_marked_as_runtime(self):
        note = clocknote.turn_note()
        self.assertTrue(note.startswith('[runtime note: it is now '), note)
        self.assertTrue(note.endswith(')]'), note)
        self.assertLess(len(note), 90)

    def test_stamp_is_the_part_of_the_day(self):
        self.assertEqual(clocknote.stamp(), clocknote.clock.band()[0])

    def test_unavailable_clock_returns_nothing_instead_of_raising(self):
        with patch.object(clocknote.clock, 'now', side_effect=RuntimeError('no clock')):
            self.assertEqual(clocknote.setup_line(), '')
            self.assertEqual(clocknote.turn_note(), '')
            self.assertIsNone(clocknote.stamp())
            self.assertEqual(clocknote.instruction('BASE'), 'BASE ' + clocknote.RULE)

    def test_instruction_carries_the_rule_and_the_clock(self):
        text = clocknote.instruction('BASE')
        self.assertTrue(text.startswith('BASE '))
        self.assertIn('never speak it aloud', text)
        self.assertIn('IST', text)


class SetupInstructionTests(unittest.TestCase):
    def test_manual_voice_setup_has_the_clock(self):
        text = DuplexTurn('DUMMY', lambda: True).setup()['setup']['systemInstruction']['parts'][0]['text']
        self.assertIn('never speak it aloud', text)
        self.assertIn('IST', text)
        self.assertIn('Do not claim to be human', text)

    def test_group_voice_setup_has_the_clock_and_keeps_its_own_persona(self):
        text = GroupTurn('FAKE', lambda: True).setup()['setup']['systemInstruction']['parts'][0]['text']
        self.assertIn('never speak it aloud', text)
        self.assertIn('IST', text)
        self.assertIn('Do not claim to recognize', text)


class RefreshTests(unittest.IsolatedAsyncioTestCase):
    def flow(self):
        turn = DuplexTurn('DUMMY', lambda: True)
        turn.ws = Socket()
        bridge = types.SimpleNamespace(audio=asyncio.Queue(), write=AsyncMock())
        return DuplexFlow(turn, bridge)

    async def stop(self, task):
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    def ended(self, flow):
        return any('activityEnd' in m.get('realtimeInput', {}) for m in flow.turn.ws.sent)

    async def spin(self, condition):
        for _ in range(5000):
            if condition():
                return
            await asyncio.sleep(0)
        self.fail('expected state not reached')

    def utterance(self, flow, epoch=1):
        flow.bridge.audio.put_nowait({'type': 'speech_start', 'epoch': epoch})
        flow.bridge.audio.put_nowait({'type': 'audio', 'epoch': epoch,
                                      'data': base64.b64encode(bytes(640)).decode()})
        flow.bridge.audio.put_nowait({'type': 'speech_end', 'epoch': epoch})

    def notes(self, flow):
        return [m['realtimeInput']['text'] for m in flow.turn.ws.sent
                if 'text' in m.get('realtimeInput', {})]

    async def test_a_turn_in_the_same_part_of_the_day_sends_no_extra_message(self):
        flow = self.flow()
        flow.clock = clocknote.stamp()
        task = asyncio.create_task(flow.send_input())
        self.utterance(flow)
        await self.spin(lambda: self.ended(flow))
        self.assertEqual(flow.turn.ws.sent[0], {'realtimeInput': {'activityStart': {}}})
        self.assertEqual(self.notes(flow), [])
        await self.stop(task)

    async def test_a_new_part_of_the_day_refreshes_the_clock(self):
        flow = self.flow()
        flow.clock = 'not-a-band'  # whatever the session was told, it has moved on
        task = asyncio.create_task(flow.send_input())
        self.utterance(flow)
        await self.spin(lambda: self.ended(flow))
        sent = flow.turn.ws.sent
        self.assertEqual(sent[0], {'realtimeInput': {'activityStart': {}}})
        self.assertTrue(sent[1]['realtimeInput']['text'].startswith('[runtime note: it is now '))
        self.assertIn('activityEnd', sent[-1]['realtimeInput'])
        self.assertEqual(flow.clock, clocknote.stamp())
        await self.stop(task)

    async def test_the_refresh_never_repeats_within_the_same_part_of_the_day(self):
        flow = self.flow()
        flow.clock = 'not-a-band'
        task = asyncio.create_task(flow.send_input())
        self.utterance(flow)
        await self.spin(lambda: self.ended(flow))
        self.assertEqual(len(self.notes(flow)), 1)
        flow.pending = None  # second utterance in the same session, same hour
        self.utterance(flow, epoch=2)
        await self.spin(lambda: len([m for m in flow.turn.ws.sent
                                     if 'activityEnd' in m.get('realtimeInput', {})]) == 2)
        self.assertEqual(len(self.notes(flow)), 1)
        await self.stop(task)

    async def test_a_failed_note_does_not_cost_the_turn(self):
        flow = self.flow()
        flow.clock = 'not-a-band'
        original = flow.turn.ws.send_json

        async def picky(value):
            if 'text' in (value.get('realtimeInput') or {}):
                raise RuntimeError('note rejected')
            await original(value)

        flow.turn.ws.send_json = picky
        task = asyncio.create_task(flow.send_input())
        self.utterance(flow)
        await self.spin(lambda: self.ended(flow))
        self.assertEqual(self.notes(flow), [])
        self.assertIn('activityEnd', flow.turn.ws.sent[-1]['realtimeInput'])
        await self.stop(task)

    async def test_no_clock_no_note(self):
        flow = self.flow()
        task = asyncio.create_task(flow.send_input())
        with patch.object(clocknote, 'stamp', return_value=None):
            self.utterance(flow)
            await self.spin(lambda: self.ended(flow))
        self.assertEqual(self.notes(flow), [])
        await self.stop(task)


if __name__ == '__main__':
    unittest.main()
