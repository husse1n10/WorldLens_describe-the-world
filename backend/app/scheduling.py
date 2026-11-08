"""One CPU job at a time, with priority for an active interactive request."""

import asyncio
import heapq
from contextlib import asynccontextmanager
from itertools import count


class InferenceGate:
    def __init__(self):
        self.condition = asyncio.Condition()
        self.waiters = []
        self.sequence = count()
        self.active = False
        self.reservations = 0

    @asynccontextmanager
    async def interactive(self):
        # Reserve the gap between query embedding, retrieval and answering too.
        async with self.condition:
            self.reservations += 1
            self.condition.notify_all()
        try:
            yield
        finally:
            async with self.condition:
                self.reservations -= 1
                self.condition.notify_all()

    @asynccontextmanager
    async def hold(self, priority=10):
        ticket = (priority, next(self.sequence))
        acquired = False
        try:
            async with self.condition:
                heapq.heappush(self.waiters, ticket)
                await self.condition.wait_for(lambda: not self.active and self.waiters[0] == ticket
                                              and (priority == 0 or self.reservations == 0))
                heapq.heappop(self.waiters)
                self.active = acquired = True
            yield
        finally:
            async with self.condition:
                if acquired:
                    self.active = False
                elif ticket in self.waiters:
                    self.waiters.remove(ticket)
                    heapq.heapify(self.waiters)
                self.condition.notify_all()
