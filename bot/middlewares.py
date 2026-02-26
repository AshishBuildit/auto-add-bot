from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from services.telegram_client import TelethonService


class TelethonMiddleware(BaseMiddleware):
    """Injects the shared TelethonService into every handler's ``data`` dict.

    Usage in handlers:
        async def my_handler(message: Message, telethon: TelethonService): ...
    """

    def __init__(self, telethon_service: TelethonService) -> None:
        self.telethon_service = telethon_service

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        data["telethon"] = self.telethon_service
        return await handler(event, data)
