"""One message at a time, in arrival order (Fazal, 2026-12-14).

He reported that under load Kristy lags badly and that when two members send a
request in the same breath, one gets an answer while the other gets an error
("Paimon ate my thoughts"). His fix, and this module: one queue, one request at
a time, in arrival order.

Why one queue instead of the old per-channel lock:

  * different channels used to call the brain at the same moment, which is the
    lag and the API contention under load;
  * a line recorded for a second member while the first reply was being built
    could change that channel's history mid-read, so the brain raised and that
    member got the fallback line instead of an answer.

asyncio.Lock hands the lock to waiters in the order they started waiting, so
arrival order is what the queue delivers. Nothing is dropped and nothing is
merged.
"""

import asyncio
import logging
import time

log = logging.getLogger("kristy.queue")

# A message that waits longer than this is worth one log line. Anything
# shorter is normal and stays quiet.
SLOW_WAIT_SECONDS = 0.5


class MessageQueue:
    """Serializes message handling: one message at a time, in arrival order."""

    def __init__(self, slow_wait=SLOW_WAIT_SECONDS):
        self._lock = None
        self._loop = None
        self._slow_wait = slow_wait
        self.handled = 0          # messages that reached the front of the queue
        self.longest_wait = 0.0   # seconds the unluckiest message waited

    def _current_lock(self):
        """The lock for the loop this message is running on.

        Made on first use: an asyncio.Lock created at import time binds to the
        first loop that touches it, and a bot restarted into a fresh loop (or a
        test) would otherwise fail with "bound to a different event loop".
        """
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            self._lock = asyncio.Lock()
            self._loop = loop
        return self._lock

    @property
    def busy(self):
        return bool(self._lock is not None and self._lock.locked())

    async def run(self, channel_id, handler, *args):
        """Wait for the request ahead, then handle this message."""
        queued_at = time.monotonic()
        async with self._current_lock():
            waited = time.monotonic() - queued_at
            if waited > self.longest_wait:
                self.longest_wait = waited
            if waited >= self._slow_wait:
                log.info("queue: waited %.1fs behind the request ahead (channel=%s)",
                         waited, channel_id)
            self.handled += 1
            return await handler(*args)
