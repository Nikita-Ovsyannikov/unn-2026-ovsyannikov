import asyncio
import unittest
from typing import Any, override

from fake import Fake, coro

from bot.dispatcher import Dispatcher
from bot.handlers.handler import Handler, HandlerStatus
from bot.messenger import Messenger
from bot.storage import Storage, User


class RecordingHandler(Handler):
    def __init__(
        self, name: str, can_handle: bool, status: HandlerStatus, calls: list[str]
    ) -> None:
        self._name = name
        self._can_handle = can_handle
        self._status = status
        self._calls = calls

    @override
    def can_handle(self, _update: dict[str, Any], _state: str | None) -> bool:
        return self._can_handle

    @override
    async def handle(
        self,
        _update: dict[str, Any],
        _state: str | None,
        _messenger: Messenger,
        _storage: Storage,
    ) -> HandlerStatus:
        self._calls.append(self._name)
        return self._status


class StateReadingHandler(Handler):
    def __init__(self, states: list[str | None], holder: list[User | None]) -> None:
        self._states = states
        self._holder = holder

    @override
    def can_handle(self, _update: dict[str, Any], state: str | None) -> bool:
        self._states.append(state)
        return True

    @override
    async def handle(
        self,
        _update: dict[str, Any],
        _state: str | None,
        _messenger: Messenger,
        _storage: Storage,
    ) -> HandlerStatus:
        self._holder[0] = User(
            id=1,
            telegram_user_id=7,
            telegram_first_name="Ivan",
            telegram_last_name=None,
            telegram_username=None,
            created_at=1,
            updated_at=1,
            state="waiting_for_pizza_size",
            order={"type": "pepperoni"},
        )
        return HandlerStatus.CONTINUE


class BlockingHandler(Handler):
    def __init__(
        self, started: asyncio.Event, release: asyncio.Event, log: list[int]
    ) -> None:
        self._started = started
        self._release = release
        self._log = log

    @override
    def can_handle(self, _update: dict[str, Any], _state: str | None) -> bool:
        return True

    @override
    async def handle(
        self,
        update: dict[str, Any],
        _state: str | None,
        _messenger: Messenger,
        _storage: Storage,
    ) -> HandlerStatus:
        self._log.append(update["update_id"])
        self._started.set()
        await self._release.wait()
        return HandlerStatus.STOP


def _message(update_id: int, user_id: int) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "from": {"id": user_id, "first_name": "Ivan"},
            "chat": {"id": user_id},
            "text": "hi",
        },
    }


class DispatcherChainTest(unittest.IsolatedAsyncioTestCase):
    async def dispatch(self, first: RecordingHandler, second: RecordingHandler) -> None:
        dispatcher = Dispatcher(Fake({}), Fake({}))
        dispatcher.add_handlers(first, second)
        await dispatcher.dispatch({"update_id": 1})

    async def test_stop_breaks_chain(self) -> None:
        calls: list[str] = []
        await self.dispatch(
            RecordingHandler(
                name="first",
                can_handle=True,
                status=HandlerStatus.STOP,
                calls=calls,
            ),
            RecordingHandler(
                name="second",
                can_handle=True,
                status=HandlerStatus.STOP,
                calls=calls,
            ),
        )

        self.assertEqual(calls, ["first"])

    async def test_continue_passes_to_next_handler(self) -> None:
        calls: list[str] = []
        await self.dispatch(
            RecordingHandler(
                name="first",
                can_handle=True,
                status=HandlerStatus.CONTINUE,
                calls=calls,
            ),
            RecordingHandler(
                name="second",
                can_handle=True,
                status=HandlerStatus.STOP,
                calls=calls,
            ),
        )

        self.assertEqual(calls, ["first", "second"])

    async def test_handler_that_cannot_handle_is_skipped(self) -> None:
        calls: list[str] = []
        await self.dispatch(
            RecordingHandler(
                name="first",
                can_handle=False,
                status=HandlerStatus.STOP,
                calls=calls,
            ),
            RecordingHandler(
                name="second",
                can_handle=True,
                status=HandlerStatus.STOP,
                calls=calls,
            ),
        )

        self.assertEqual(calls, ["second"])

    async def test_state_is_read_once(self) -> None:
        holder: list[User | None] = [
            User(
                id=1,
                telegram_user_id=7,
                telegram_first_name="Ivan",
                telegram_last_name=None,
                telegram_username=None,
                created_at=1,
                updated_at=1,
                state="waiting_for_pizza_type",
                order={},
            )
        ]
        seen: list[str | None] = []
        reads: list[int] = []

        def get_user(telegram_user_id: int) -> User | None:
            reads.append(telegram_user_id)
            return holder[0]

        storage: Storage = Fake({"get_user": coro(get_user)})
        dispatcher = Dispatcher(Fake({}), storage)
        dispatcher.add_handlers(
            StateReadingHandler(seen, holder),
            StateReadingHandler(seen, holder),
        )
        await dispatcher.dispatch(
            {
                "update_id": 1,
                "message": {
                    "from": {"id": 7, "first_name": "Ivan"},
                    "chat": {"id": 7},
                    "text": "hi",
                },
            }
        )

        self.assertEqual(reads, [7])
        self.assertEqual(seen, ["waiting_for_pizza_type", "waiting_for_pizza_type"])

    async def test_same_user_updates_run_one_at_a_time(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()
        log: list[int] = []
        dispatcher = Dispatcher(
            Fake({}),
            Fake({"get_user": coro(lambda _telegram_user_id: None)}),
        )
        dispatcher.add_handlers(BlockingHandler(started, release, log))

        first = asyncio.create_task(dispatcher.dispatch(_message(1, 7)))
        await started.wait()
        second = asyncio.create_task(dispatcher.dispatch(_message(2, 7)))
        await asyncio.sleep(0.05)
        self.assertEqual(log, [1])
        release.set()
        await asyncio.gather(first, second)
        self.assertEqual(log, [1, 2])
