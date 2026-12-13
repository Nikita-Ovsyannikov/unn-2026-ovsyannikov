import asyncio
import logging
import os

import aiohttp

from bot.clock import Clock, SystemClock
from bot.dispatcher import Dispatcher
from bot.handlers import get_handlers
from bot.long_polling import start_long_polling
from bot.messenger import Messenger
from bot.sqlite_storage import SqliteStorage
from bot.telegram_messenger import REQUEST_TIMEOUT, TelegramMessenger

logger = logging.getLogger(__name__)


async def amain() -> None:
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        messenger: Messenger = TelegramMessenger(
            token=os.environ["TELEGRAM_TOKEN"],
            base_url=os.environ.get("TELEGRAM_BASE_URL") or "https://api.telegram.org",
            session=session,
        )
        storage = await SqliteStorage.create(
            path=os.environ.get("DATABASE_PATH", "database.sqlite"),
            migrations_dir=os.environ.get("MIGRATIONS_DIR", "migrations"),
        )
        try:
            clock: Clock = SystemClock()
            dispatcher = Dispatcher(messenger, storage)
            dispatcher.add_handlers(*get_handlers(clock))
            await start_long_polling(dispatcher, messenger)
        finally:
            await storage.aclose()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s.%(msecs)03d %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        asyncio.run(amain())
    except KeyboardInterrupt:
        logger.info("Bye!")


if __name__ == "__main__":
    main()
