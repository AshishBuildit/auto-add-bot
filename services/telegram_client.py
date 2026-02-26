import asyncio
import logging
from typing import Awaitable, Callable

from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    FreshChangeAdminsForbiddenError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    SessionPasswordNeededError,
)
from telethon.tl.functions.channels import EditAdminRequest
from telethon.tl.types import (
    Channel,
    ChatAdminRights,
    InputChannel,
    InputUser,
)

from config import settings

logger = logging.getLogger(__name__)

# Type alias: async callback(done, total, channel_dict, status_str)
ProgressCallback = Callable[[int, int, dict, str], Awaitable[None]]


class TelethonService:
    """Wraps a Telethon MTProto user client.

    Lifecycle:
        await svc.connect()          — connect (no interactive prompt)
        await svc.is_authorized()    — check if session is valid
        # If not authorized, use send_code / sign_in / sign_in_2fa via the bot
        await svc.stop()             — disconnect cleanly
    """

    def __init__(self) -> None:
        self.client = TelegramClient(
            settings.SESSION_NAME,
            settings.API_ID,
            settings.API_HASH,
        )

    async def connect(self) -> None:
        """Connect without interactive auth.  Never prompts the terminal."""
        await self.client.connect()
        if await self.client.is_user_authorized():
            me = await self.client.get_me()
            logger.info("Telethon: authorized as %s (id=%s)", me.username, me.id)
        else:
            logger.info("Telethon: connected — awaiting in-bot authentication")

    async def stop(self) -> None:
        if self.client.is_connected():
            await self.client.disconnect()

    # ── Auth helpers (used by bot/handlers/auth.py) ────────────────────────────

    async def is_authorized(self) -> bool:
        return await self.client.is_user_authorized()

    async def send_code(self, phone: str) -> str:
        """Send OTP to *phone*.  Returns the phone_code_hash needed for sign_in."""
        sent = await self.client.send_code_request(phone)
        return sent.phone_code_hash

    async def sign_in(
        self, phone: str, code: str, phone_code_hash: str
    ) -> None:
        """Sign in with OTP.  Raises SessionPasswordNeededError when 2FA is on."""
        await self.client.sign_in(phone, code, phone_code_hash=phone_code_hash)

    async def sign_in_2fa(self, password: str) -> None:
        """Complete sign-in when 2FA is required."""
        await self.client.sign_in(password=password)

    # Re-export common errors so callers don't import from telethon directly
    PhoneCodeInvalidError = PhoneCodeInvalidError
    PhoneCodeExpiredError = PhoneCodeExpiredError
    SessionPasswordNeededError = SessionPasswordNeededError

    # ── Channel helpers ───────────────────────────────────────────────────────

    async def get_admin_channels(self) -> list[dict]:
        """Return all channels/megagroups where the authenticated user is admin or owner.

        Optimised for large accounts:
        1. Collect all Channel entities via iter_dialogs (paginated automatically).
        2. Check permissions in parallel (semaphore=15) so 1000 channels takes
           ~seconds instead of minutes.

        Each entry is a plain dict (safely storable in aiogram FSMContext):
            {"id": int, "title": str, "access_hash": int, "is_broadcast": bool}
        """
        # Pass 1: collect all Channel entities from dialogs
        entities: list[Channel] = []
        async for dialog in self.client.iter_dialogs():
            if isinstance(dialog.entity, Channel):
                entities.append(dialog.entity)

        # Pass 2: check permissions concurrently
        sem = asyncio.Semaphore(15)

        async def _check(entity: Channel) -> dict | None:
            async with sem:
                try:
                    perms = await self.client.get_permissions(entity, "me")
                    if perms.is_admin or perms.is_creator:
                        return {
                            "id": entity.id,
                            "title": entity.title,
                            "access_hash": entity.access_hash,
                            "is_broadcast": bool(entity.broadcast),
                        }
                except Exception as exc:
                    logger.debug(
                        "Skipping %s: %s", getattr(entity, "title", entity.id), exc
                    )
                return None

        raw = await asyncio.gather(*[_check(e) for e in entities])
        return [r for r in raw if r is not None]

    # ── User / target helpers ────────────────────────────────────────────────

    async def resolve_user(self, username_or_id: str) -> dict:
        """Resolve @username or numeric ID to a safe serialisable dict.

        Returns:
            {"id": int, "access_hash": int, "name": str}
        """
        target = username_or_id.strip()
        if target.lstrip("-").isdigit():
            target = int(target)
        user = await self.client.get_entity(target)
        display = (
            f"@{user.username}"
            if getattr(user, "username", None)
            else getattr(user, "first_name", str(user.id))
        )
        return {
            "id": user.id,
            "access_hash": user.access_hash,
            "name": display,
        }

    # ── Admin promotion ──────────────────────────────────────────────────────

    async def add_admin(
        self,
        channel: dict,
        target: dict,
        title: str = "Admin",
    ) -> None:
        """Promote *target* to admin in *channel* with ALL available admin rights."""
        input_channel = InputChannel(channel["id"], channel["access_hash"])
        input_user = InputUser(target["id"], target["access_hash"])

        await self.client(
            EditAdminRequest(
                channel=input_channel,
                user_id=input_user,
                admin_rights=ChatAdminRights(
                    change_info=True,
                    post_messages=True,    # broadcast channels
                    edit_messages=True,    # broadcast channels
                    delete_messages=True,
                    ban_users=True,        # groups / megagroups
                    invite_users=True,
                    pin_messages=True,
                    add_admins=True,       # can promote other admins
                    anonymous=False,       # keep identity visible
                    manage_call=True,
                    other=True,            # generic "manage chat"
                    manage_topics=True,    # forum topics
                    post_stories=True,
                    edit_stories=True,
                    delete_stories=True,
                ),
                rank=title,
            )
        )

    # ── Bulk concurrent promotion ─────────────────────────────────────────────

    async def add_admins_bulk(
        self,
        channels: list[dict],
        target: dict,
        on_progress: "ProgressCallback | None" = None,
        concurrency: int = 8,
    ) -> "tuple[list[dict], list[dict], list[tuple[dict, str]]]":
        """Promote *target* in every channel concurrently.

        Args:
            channels:    list of channel dicts from get_admin_channels()
            target:      target dict from resolve_user()
            on_progress: async callback(done, total, channel, status)
                         status is one of: \"ok\" | \"fresh\" | \"flood\" | \"error\"
            concurrency: max simultaneous Telegram requests (default 8)

        Returns:
            (successes, fresh_retryable, hard_failures)
            hard_failures is a list of (channel_dict, error_string)
        """
        sem = asyncio.Semaphore(concurrency)
        total = len(channels)
        done_count = 0

        successes: list[dict] = []
        retryable: list[dict] = []
        failures: list[tuple[dict, str]] = []

        async def _promote(ch: dict) -> None:
            nonlocal done_count
            status = "error"
            async with sem:
                MAX_RETRIES = 3
                for attempt in range(MAX_RETRIES):
                    try:
                        await self.add_admin(ch, target)
                        successes.append(ch)
                        status = "ok"
                        break

                    except FreshChangeAdminsForbiddenError:
                        retryable.append(ch)
                        status = "fresh"
                        break

                    except FloodWaitError as e:
                        wait = e.seconds + 2
                        logger.warning(
                            "FloodWait %ds on '%s' (attempt %d/%d)",
                            wait, ch["title"], attempt + 1, MAX_RETRIES,
                        )
                        if attempt < MAX_RETRIES - 1:
                            await asyncio.sleep(wait)
                            continue
                        failures.append((ch, f"FloodWait persisted ({e.seconds}s)"))
                        status = "flood"
                        break

                    except Exception as exc:
                        failures.append((ch, str(exc)[:120]))
                        status = "error"
                        break

                done_count += 1
                if on_progress:
                    await on_progress(done_count, total, ch, status)

        await asyncio.gather(*[_promote(ch) for ch in channels])
        return successes, retryable, failures
