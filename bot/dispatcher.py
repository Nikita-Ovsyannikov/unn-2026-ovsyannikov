import asyncio
from typing import Any

from bot.handlers.handler import Handler, HandlerStatus
from bot.messenger import Messenger
from bot.storage import Storage
from bot.telegram_update import telegram_user_id


class Dispatcher:
    def __init__(self, messenger: Messenger, storage: Storage) -> None:
        self._messenger = messenger
        self._storage = storage
        self._handlers: list[Handler] = []
        self._user_locks: dict[int, asyncio.Lock] = {}
        self._locks_guard = asyncio.Lock()

    def add_handlers(self, *handlers: Handler) -> None:
        self._handlers.extend(handlers)

    async def dispatch(self, update: dict[str, Any]) -> None:
        user_id = telegram_user_id(update)
        if user_id is None:
            await self._run_handlers(update)
            return
        lock = await self._lock_for(user_id)
        async with lock:
            await self._run_handlers(update)

    async def _run_handlers(self, update: dict[str, Any]) -> None:
        state = await self._user_state(update)
        for handler in self._handlers:
            if not handler.can_handle(update, state):
                continue
            status = await handler.handle(update, state, self._messenger, self._storage)
            if status == HandlerStatus.STOP:
                break

    async def _user_state(self, update: dict[str, Any]) -> str | None:
        user_id = telegram_user_id(update)
        if user_id is None:
            return None
        user = await self._storage.get_user(user_id)
        if user is None:
            return None
        return user.state

    async def _lock_for(self, user_id: int) -> asyncio.Lock:
        async with self._locks_guard:
            lock = self._user_locks.get(user_id)
            if lock is None:
                lock = asyncio.Lock()
                self._user_locks[user_id] = lock
            return lock
