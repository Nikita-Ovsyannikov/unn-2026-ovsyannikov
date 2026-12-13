# unn-2026-ovsyannikov

Учебный асинхронный бот для заказа пиццы в Telegram. Пользователь выбирает пиццу, размер и напиток кнопками.
Состояние заказа хранится в SQLite. Написан на Python с `asyncio`: HTTP к Telegram Bot API идёт через `aiohttp`, база — через `aiosqlite`.

## Как устроен бот

- `bot/messenger.py` — абстрактный интерфейс `Messenger` (async).
- `bot/telegram_messenger.py` — реализация `Messenger` для Telegram Bot API на `aiohttp.ClientSession`.
- `bot/storage.py` — абстрактный интерфейс `Storage` (async).
- `bot/sqlite_storage.py` — реализация `Storage` на `aiosqlite` (WAL). При создании применяет `migrations/*.sql`.
- `bot/long_polling.py` — producer–consumer: `produce_updates` вызывает `getUpdates` и кладёт апдейты в `asyncio.Queue`; `consume_updates` диспатчит из очереди. Следующий long poll не ждёт HTTP к пользователю. Запрашивает `message` и `callback_query`.
- `bot/dispatcher.py` — цепочка обязанностей. Статус пользователя читается один раз перед проходом по обработчикам. `HandlerStatus.STOP` обрывает проход. Апдейты одного `telegram_user_id` сериализуются локом.
- `bot/handlers/` — обработчики, порядок в `get_handlers()`:
  - `update_logger.py` — пишет весь update в `telegram_updates` и передаёт дальше;
  - `ensure_user.py` — создаёт или обновляет пользователя и передаёт дальше;
  - `pizza_type.py` — выбор пиццы, а после `finished` начало нового заказа;
  - `pizza_size.py` — выбор размера;
  - `pizza_drink.py` — выбор напитка и итог заказа.

Независимые вызовы Bot API внутри шага (`deleteMessage`, `sendMessage`, `answerCallbackQuery`) идут параллельно после записи заказа в SQLite.

Шаги заказа: `waiting_for_pizza_type` → `waiting_for_pizza_size` → `waiting_for_drink` → `finished`.
Обычное сообщение повторяет клавиатуру текущего шага. Текст `/start` сбрасывает заказ и снова показывает пиццы. Следующее событие после `finished` начинает новый заказ.

## Переменные окружения

| Переменная          | Обязательная | Описание                                                                      |
|---------------------|--------------|-------------------------------------------------------------------------------|
| `TELEGRAM_TOKEN`    | да           | Токен бота, выдаёт [@BotFather](https://t.me/BotFather)                       |
| `TELEGRAM_BASE_URL` | нет          | Адрес Bot API без хвоста. По умолчанию `https://api.telegram.org`             |
| `DATABASE_PATH`     | нет          | Файл SQLite. По умолчанию `database.sqlite` в текущем каталоге                |
| `MIGRATIONS_DIR`    | нет          | Каталог SQL-миграций. По умолчанию `migrations`                               |

## Запуск

Нужен [uv](https://docs.astral.sh/uv/).

```sh
make install   # установить зависимости (aiohttp, aiosqlite, ruff, mypy)
make run       # запустить локально с .env
```

Файл базы появляется рядом с каталогом `bot/`, в образ он не копируется. Остановка — `Ctrl+C`.

## Проверки

```sh
make check   # всё сразу: форматирование, линтер, типы, тесты
make test    # только тесты (unittest)
make ruff-cs-fix ruff-linter-fix   # автоисправление стиля и линтера
```

## Docker

При старте контейнера процесс создаёт `/data/database.sqlite`, если файла ещё нет, и выполняет SQL из `migrations/`. Повторный запуск не пересоздаёт таблицы.

```sh
make build
docker run --rm \
    -e TELEGRAM_TOKEN=<токен> \
    -e TELEGRAM_BASE_URL=https://api.telegram.org \
    -v pizza-data:/data \
    unn-2026-ovsyannikov
```

Том на `/data` необязателен. С ним файл базы переживает перезапуск контейнера.
