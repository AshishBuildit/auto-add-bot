from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from config import settings
from services.telegram_client import TelethonService

router = Router()


@router.message(Command("start", "help"))
async def cmd_start(
    message: Message,
    telethon: TelethonService,
) -> None:
    if message.from_user.id != settings.ALLOWED_USER_ID:
        return

    authorized = await telethon.is_authorized()
    auth_line = (
        "✅ <b>Logged in</b> — ready to use."
        if authorized
        else "⚠️ <b>Not logged in</b> — run /auth first."
    )

    await message.answer(
        "👋 <b>Auto-Add Admin Bot</b>\n\n"
        f"{auth_line}\n\n"
        "<b>Commands:</b>\n"
        "  /auth — log in with your Telegram account\n"
        "  /addadmin @username — promote someone in bulk\n"
        "  /cancel — abort the current flow\n\n"
        "<b>Flow:</b>\n"
        "1️⃣  /addadmin @bot_or_user\n"
        "2️⃣  Tap channels to select (✅ toggles, Select All available)\n"
        "3️⃣  Confirm — promotions run concurrently with live progress\n"
        "4️⃣  If blocked by session freshness, a Retry button appears",
        parse_mode="HTML",
    )
