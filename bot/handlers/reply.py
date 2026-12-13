import asyncio
import contextlib
from collections.abc import Awaitable
from typing import Any

from bot.catalog import inline_keyboard
from bot.messenger import Messenger
from bot.storage import Storage
from bot.telegram_update import callback_message_id, callback_query_id, chat_id


async def send_menu(
    messenger: Messenger,
    chat_id: int,
    text: str,
    options: tuple[tuple[str, str], ...],
) -> None:
    await messenger.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=inline_keyboard(options),
    )


async def drop_keyboard(update: dict[str, Any], messenger: Messenger) -> None:
    message_id = callback_message_id(update)
    target_chat = chat_id(update)
    if message_id is None or target_chat is None:
        return
    with contextlib.suppress(Exception):
        await messenger.delete_message(chat_id=target_chat, message_id=message_id)


async def acknowledge(update: dict[str, Any], messenger: Messenger) -> None:
    query_id = callback_query_id(update)
    if query_id is None:
        return
    with contextlib.suppress(Exception):
        await messenger.answer_callback_query(callback_query_id=query_id)


async def notify(
    update: dict[str, Any],
    messenger: Messenger,
    *actions: Awaitable[object],
) -> None:
    await asyncio.gather(
        drop_keyboard(update, messenger),
        acknowledge(update, messenger),
        *actions,
    )


async def remembered_order(storage: Storage, telegram_user_id: int) -> dict[str, str]:
    user = await storage.get_user(telegram_user_id)
    if user is None:
        return {}
    return dict(user.order)
