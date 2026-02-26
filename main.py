import asyncio
import logging
import signal

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from bot.handlers import add_admin, start
from bot.handlers import auth as auth_handler
from bot.middlewares import TelethonMiddleware
from config import settings
from services.telegram_client import TelethonService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    # ── Telethon MTProto client ───────────────────────────────────────────────
    # connect() never prompts the terminal — auth happens through the bot (/auth)
    telethon_service = TelethonService()
    await telethon_service.connect()

    # ── aiogram bot + dispatcher ──────────────────────────────────────────────
    bot = Bot(
        token=settings.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    # Inject TelethonService into every handler via middleware
    dp.update.middleware(TelethonMiddleware(telethon_service))

    # Register routers (auth first so /cancel works globally)
    dp.include_router(auth_handler.router)
    dp.include_router(start.router)
    dp.include_router(add_admin.router)

    logger.info("Bot is running. Press Ctrl+C to stop.")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    except asyncio.CancelledError:
        pass  # clean shutdown via Ctrl+C
    finally:
        logger.info("Shutting down…")
        try:
            await telethon_service.stop()
        except Exception:
            pass
        try:
            await bot.session.close()
        except Exception:
            pass
        logger.info("Goodbye.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass  # suppress the traceback — shutdown was intentional
