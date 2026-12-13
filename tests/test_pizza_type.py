import unittest
from typing import Any

from fake import Fake, coro

from bot.catalog import (
    FINISHED,
    WAITING_FOR_DRINK,
    WAITING_FOR_PIZZA_SIZE,
    WAITING_FOR_PIZZA_TYPE,
)
from bot.clock import Clock
from bot.handlers.handler import HandlerStatus
from bot.handlers.pizza_type import PizzaTypeHandler
from bot.messenger import Messenger
from bot.storage import Storage


def _clock(now: int) -> Clock:
    return Fake({"now": lambda: now})


def _text(text: str) -> dict[str, Any]:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "from": {"id": 7, "first_name": "Ivan"},
            "chat": {"id": 99, "type": "private"},
            "text": text,
        },
    }


def _column(message: dict[str, Any], field: str) -> list[Any]:
    keyboard = message["reply_markup"]["inline_keyboard"]
    return [row[0][field] for row in keyboard]


def _callback(data: str) -> dict[str, Any]:
    return {
        "update_id": 2,
        "callback_query": {
            "id": "cb-1",
            "from": {"id": 7, "first_name": "Ivan"},
            "message": {"message_id": 1, "chat": {"id": 99, "type": "private"}},
            "data": data,
        },
    }


class PizzaTypeHandlerTest(unittest.IsolatedAsyncioTestCase):
    def test_can_handle_type_and_finished_only(self) -> None:
        handler = PizzaTypeHandler(_clock(0))
        update = _text("привет")

        self.assertTrue(handler.can_handle(update, None))
        self.assertTrue(handler.can_handle(update, WAITING_FOR_PIZZA_TYPE))
        self.assertTrue(handler.can_handle(update, FINISHED))
        self.assertFalse(handler.can_handle(update, WAITING_FOR_PIZZA_SIZE))
        self.assertFalse(handler.can_handle({"update_id": 1}, WAITING_FOR_PIZZA_TYPE))

    def test_start_can_handle_from_size_and_drink(self) -> None:
        handler = PizzaTypeHandler(_clock(0))

        self.assertTrue(handler.can_handle(_text("/start"), WAITING_FOR_PIZZA_SIZE))
        self.assertTrue(handler.can_handle(_text("/start"), WAITING_FOR_DRINK))
        self.assertFalse(handler.can_handle(_text("привет"), WAITING_FOR_PIZZA_SIZE))
        self.assertFalse(
            handler.can_handle(_text("/start extra"), WAITING_FOR_PIZZA_SIZE)
        )

    async def test_text_shows_pizza_menu(self) -> None:
        sent: list[dict[str, Any]] = []
        saved: list[dict[str, Any]] = []
        messenger: Messenger = Fake(
            {"send_message": coro(lambda **kwargs: sent.append(kwargs))}
        )
        storage: Storage = Fake(
            {"save_order": coro(lambda **kwargs: saved.append(kwargs))}
        )

        status = await PizzaTypeHandler(_clock(0)).handle(
            _text("привет"), WAITING_FOR_PIZZA_TYPE, messenger, storage
        )

        self.assertEqual(status, HandlerStatus.STOP)
        self.assertEqual(saved, [])
        self.assertEqual(sent[0]["chat_id"], 99)
        self.assertEqual(sent[0]["text"], "Выберите пиццу")
        self.assertEqual(
            _column(sent[0], "callback_data"),
            ["margherita", "pepperoni", "four_cheese", "hawaiian", "napoletano"],
        )
        self.assertEqual(
            _column(sent[0], "text"),
            ["Маргарита", "Пепперони", "Четыре сыра", "Гавайская", "Неаполетано"],
        )

    async def test_start_resets_order_from_size(self) -> None:
        sent: list[dict[str, Any]] = []
        saved: list[dict[str, Any]] = []
        messenger: Messenger = Fake(
            {"send_message": coro(lambda **kwargs: sent.append(kwargs))}
        )
        storage: Storage = Fake(
            {"save_order": coro(lambda **kwargs: saved.append(kwargs))}
        )

        status = await PizzaTypeHandler(_clock(5)).handle(
            _text("/start"), WAITING_FOR_PIZZA_SIZE, messenger, storage
        )

        self.assertEqual(status, HandlerStatus.STOP)
        self.assertEqual(
            saved,
            [
                {
                    "telegram_user_id": 7,
                    "state": WAITING_FOR_PIZZA_TYPE,
                    "order": {},
                    "updated_at": 5,
                }
            ],
        )
        self.assertEqual(sent[0]["text"], "Выберите пиццу")
        self.assertEqual(
            _column(sent[0], "callback_data"),
            ["margherita", "pepperoni", "four_cheese", "hawaiian", "napoletano"],
        )

    async def test_pizza_callback_advances_to_size(self) -> None:
        sent: list[dict[str, Any]] = []
        answered: list[dict[str, Any]] = []
        deleted: list[dict[str, Any]] = []
        saved: list[dict[str, Any]] = []
        messenger: Messenger = Fake(
            {
                "send_message": coro(lambda **kwargs: sent.append(kwargs)),
                "answer_callback_query": coro(lambda **kwargs: answered.append(kwargs)),
                "delete_message": coro(lambda **kwargs: deleted.append(kwargs)),
            }
        )
        storage: Storage = Fake(
            {"save_order": coro(lambda **kwargs: saved.append(kwargs))}
        )

        status = await PizzaTypeHandler(_clock(200)).handle(
            _callback("pepperoni"), WAITING_FOR_PIZZA_TYPE, messenger, storage
        )

        self.assertEqual(status, HandlerStatus.STOP)
        self.assertEqual(
            saved,
            [
                {
                    "telegram_user_id": 7,
                    "state": WAITING_FOR_PIZZA_SIZE,
                    "order": {"type": "pepperoni"},
                    "updated_at": 200,
                }
            ],
        )
        self.assertEqual(sent[0]["text"], "Выберите размер")
        self.assertEqual(
            _column(sent[0], "callback_data"), ["small", "medium", "large"]
        )
        self.assertEqual(answered, [{"callback_query_id": "cb-1"}])
        self.assertEqual(deleted, [{"chat_id": 99, "message_id": 1}])

    async def test_unknown_callback_repeats_pizza_menu(self) -> None:
        sent: list[dict[str, Any]] = []
        saved: list[dict[str, Any]] = []
        messenger: Messenger = Fake(
            {
                "send_message": coro(lambda **kwargs: sent.append(kwargs)),
                "answer_callback_query": coro(lambda **_kwargs: None),
                "delete_message": coro(lambda **_kwargs: None),
            }
        )
        storage: Storage = Fake(
            {"save_order": coro(lambda **kwargs: saved.append(kwargs))}
        )

        await PizzaTypeHandler(_clock(0)).handle(
            _callback("large"), WAITING_FOR_PIZZA_TYPE, messenger, storage
        )

        self.assertEqual(saved, [])
        self.assertEqual(sent[0]["text"], "Выберите пиццу")

    async def test_finished_starts_new_order(self) -> None:
        sent: list[dict[str, Any]] = []
        saved: list[dict[str, Any]] = []
        messenger: Messenger = Fake(
            {
                "send_message": coro(lambda **kwargs: sent.append(kwargs)),
                "answer_callback_query": coro(lambda **_kwargs: None),
                "delete_message": coro(lambda **_kwargs: None),
            }
        )
        storage: Storage = Fake(
            {"save_order": coro(lambda **kwargs: saved.append(kwargs))}
        )

        await PizzaTypeHandler(_clock(300)).handle(
            _callback("pepperoni"), FINISHED, messenger, storage
        )

        self.assertEqual(saved[0]["state"], WAITING_FOR_PIZZA_TYPE)
        self.assertEqual(saved[0]["order"], {})
        self.assertEqual(saved[0]["updated_at"], 300)
        self.assertEqual(sent[0]["text"], "Выберите пиццу")
