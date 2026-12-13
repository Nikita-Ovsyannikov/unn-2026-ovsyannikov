import asyncio
import unittest
from typing import Any

from fake import Fake, coro

from bot.dispatcher import Dispatcher
from bot.long_polling import (
    QUEUE_MAXSIZE,
    consume_updates,
    fetch_updates,
    produce_updates,
)
from bot.messenger import Messenger


def _update(update_id: int, user_id: int = 1) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "from": {"id": user_id, "first_name": "Ivan"},
            "chat": {"id": user_id, "type": "private"},
            "text": "Hello world",
        },
    }


class FetchUpdatesTest(unittest.IsolatedAsyncioTestCase):
    async def test_single_update_advances_offset(self) -> None:
        update = _update(2026)
        requested = []

        async def fake_get_updates(**params):
            requested.append(params)
            return [update]

        messenger: Messenger = Fake({"get_updates": fake_get_updates})

        updates, next_offset = await fetch_updates(messenger, offset=0)

        self.assertEqual(
            requested,
            [
                {
                    "offset": 0,
                    "limit": QUEUE_MAXSIZE,
                    "timeout": 30,
                    "allowed_updates": ["message", "callback_query"],
                }
            ],
        )
        self.assertEqual(updates, [update])
        self.assertEqual(next_offset, 2027)

    async def test_empty_updates_keeps_offset(self) -> None:
        messenger: Messenger = Fake({"get_updates": coro(lambda **_: [])})

        updates, next_offset = await fetch_updates(messenger, offset=0)

        self.assertEqual(updates, [])
        self.assertEqual(next_offset, 0)

    async def test_unordered_update_ids_uses_max_offset(self) -> None:
        update_high = {"update_id": 100, "message": {"text": "first"}}
        update_low = {"update_id": 50, "message": {"text": "second"}}
        messenger: Messenger = Fake(
            {"get_updates": coro(lambda **_: [update_high, update_low])}
        )

        updates, next_offset = await fetch_updates(messenger, offset=0)

        self.assertEqual(updates, [update_high, update_low])
        self.assertEqual(next_offset, 101)


class ProducerConsumerTest(unittest.IsolatedAsyncioTestCase):
    async def test_producer_polls_before_dispatch_finishes(self) -> None:
        first = _update(1, user_id=7)
        second = _update(2, user_id=8)
        offsets: list[int] = []
        second_poll = asyncio.Event()
        first_started = asyncio.Event()
        first_release = asyncio.Event()
        dispatched: list[dict[str, Any]] = []

        async def fake_get_updates(**params: object) -> list[dict[str, Any]]:
            offset = params["offset"]
            assert isinstance(offset, int)
            offsets.append(offset)
            if len(offsets) == 1:
                return [first]
            if len(offsets) == 2:
                second_poll.set()
                return [second]
            await asyncio.Event().wait()
            return []

        async def dispatch(update: dict[str, Any]) -> None:
            if update is first:
                first_started.set()
                await first_release.wait()
            dispatched.append(update)

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        messenger: Messenger = Fake({"get_updates": fake_get_updates})
        dispatcher: Dispatcher = Fake({"dispatch": dispatch})
        producer = asyncio.create_task(produce_updates(messenger, queue))
        consumer = asyncio.create_task(consume_updates(dispatcher, queue))
        try:
            await asyncio.wait_for(first_started.wait(), timeout=1)
            await asyncio.wait_for(second_poll.wait(), timeout=1)
            self.assertEqual(offsets[:2], [0, 2])
            self.assertNotIn(first, dispatched)
            first_release.set()
            await asyncio.wait_for(queue.join(), timeout=1)
            self.assertCountEqual(dispatched, [first, second])
        finally:
            producer.cancel()
            consumer.cancel()
            await asyncio.gather(producer, consumer, return_exceptions=True)

    async def test_consumer_keeps_going_after_dispatch_error(self) -> None:
        first = _update(1)
        second = _update(2)
        dispatched: list[int] = []

        async def dispatch(update: dict[str, Any]) -> None:
            dispatched.append(update["update_id"])
            if update["update_id"] == 1:
                raise RuntimeError("boom")

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        dispatcher: Dispatcher = Fake({"dispatch": dispatch})
        consumer = asyncio.create_task(consume_updates(dispatcher, queue))
        try:
            await queue.put(first)
            await queue.put(second)
            await asyncio.wait_for(queue.join(), timeout=1)
            self.assertEqual(dispatched, [1, 2])
        finally:
            consumer.cancel()
            await asyncio.gather(consumer, return_exceptions=True)
