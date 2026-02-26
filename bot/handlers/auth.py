import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from telethon.errors import (
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)

from bot.states import Auth
from config import settings
from services.telegram_client import TelethonService

logger = logging.getLogger(__name__)
router = Router()


def _is_owner(user_id: int) -> bool:
    return user_id == settings.ALLOWED_USER_ID


# ── /auth ──────────────────────────────────────────────────────────────────────

@router.message(Command("auth"))
async def cmd_auth(
    message: Message,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    if not _is_owner(message.from_user.id):
        return

    if await telethon.is_authorized():
        me = await telethon.client.get_me()
        name = f"@{me.username}" if me.username else me.first_name
        await message.answer(
            f"✅ Already logged in as <b>{name}</b> (id: <code>{me.id}</code>)\n"
            "Use /addadmin to promote admins.",
            parse_mode="HTML",
        )
        return

    await state.set_state(Auth.waiting_phone)
    await message.answer(
        "📱 Enter your phone number in international format:\n"
        "<code>+1234567890</code>\n\n"
        "<i>Send /cancel to abort.</i>",
        parse_mode="HTML",
    )


# ── /cancel (works in any Auth state) ─────────────────────────────────────────

@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    current = await state.get_state()
    if current and current.startswith("Auth:"):
        await state.clear()
        await message.answer("❌ Authentication cancelled.")


# ── Step 1 — receive phone number ──────────────────────────────────────────────

@router.message(Auth.waiting_phone)
async def got_phone(
    message: Message,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    if not _is_owner(message.from_user.id):
        return

    phone = message.text.strip()
    status = await message.answer("📨 Sending code…")

    try:
        phone_code_hash = await telethon.send_code(phone)
        await state.update_data(phone=phone, phone_code_hash=phone_code_hash)
        await state.set_state(Auth.waiting_code)
        await status.edit_text(
            "✅ Code sent to your Telegram app.\n\n"
            "Send the OTP (digits only, e.g. <code>12345</code>):\n"
            "<i>Send /cancel to abort.</i>",
            parse_mode="HTML",
        )
    except Exception as exc:
        logger.error("send_code failed: %s", exc)
        await status.edit_text(
            f"❌ Failed to send code: <i>{exc}</i>\n"
            "Make sure the number is correct and try /auth again.",
            parse_mode="HTML",
        )
        await state.clear()


# ── Step 2 — receive OTP code ──────────────────────────────────────────────────

@router.message(Auth.waiting_code)
async def got_code(
    message: Message,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    if not _is_owner(message.from_user.id):
        return

    data = await state.get_data()
    code = message.text.strip().replace(" ", "")

    try:
        await telethon.sign_in(data["phone"], code, data["phone_code_hash"])
        me = await telethon.client.get_me()
        name = f"@{me.username}" if me.username else me.first_name
        await state.clear()
        await message.answer(
            f"✅ Logged in as <b>{name}</b> (id: <code>{me.id}</code>)\n\n"
            "You can now use /addadmin.",
            parse_mode="HTML",
        )
        logger.info("Telethon: signed in via bot as %s (id=%s)", me.username, me.id)

    except SessionPasswordNeededError:
        await state.set_state(Auth.waiting_2fa)
        await message.answer(
            "🔐 Two-factor authentication is enabled.\n"
            "Send your 2FA cloud password:\n\n"
            "<i>Send /cancel to abort.</i>",
            parse_mode="HTML",
        )

    except PhoneCodeInvalidError:
        await message.answer("❌ Wrong code. Try again (send just the digits):")

    except PhoneCodeExpiredError:
        await state.clear()
        await message.answer("❌ Code expired. Run /auth again.")

    except Exception as exc:
        logger.error("sign_in failed: %s", exc)
        await message.answer(
            f"❌ Login failed: <i>{exc}</i>\nRun /auth again.",
            parse_mode="HTML",
        )
        await state.clear()


# ── Step 3 — receive 2FA password ─────────────────────────────────────────────

@router.message(Auth.waiting_2fa)
async def got_2fa(
    message: Message,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    if not _is_owner(message.from_user.id):
        return

    try:
        await telethon.sign_in_2fa(message.text.strip())
        me = await telethon.client.get_me()
        name = f"@{me.username}" if me.username else me.first_name
        await state.clear()
        await message.answer(
            f"✅ Logged in as <b>{name}</b> (id: <code>{me.id}</code>)\n\n"
            "You can now use /addadmin.",
            parse_mode="HTML",
        )
        logger.info("Telethon: signed in via bot (2FA) as %s (id=%s)", me.username, me.id)

    except Exception as exc:
        logger.error("sign_in_2fa failed: %s", exc)
        await message.answer(
            f"❌ Wrong password or error: <i>{exc}</i>\n"
            "Try again or /cancel:",
            parse_mode="HTML",
        )
