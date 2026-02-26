import logging
import time

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from telethon.errors import FreshChangeAdminsForbiddenError

from bot.keyboards.channel_kb import build_channel_keyboard
from bot.states import AddAdmin
from config import settings
from services.telegram_client import TelethonService

logger = logging.getLogger(__name__)
router = Router()


# ── Guard helper ──────────────────────────────────────────────────────────────

def _is_owner(user_id: int) -> bool:
    return user_id == settings.ALLOWED_USER_ID


# ── Progress reporter — debounced message edits ───────────────────────────────

class _ProgressReporter:
    """Throttles Telegram message edits to at most one per DEBOUNCE_SECS.

    For 1000+ channels, editing on every completion would hit Telegram's
    1 edit/sec rate limit instantly. We instead edit every 2 s or on
    the final completion.
    """

    DEBOUNCE_SECS = 2.0

    def __init__(self, message, target_name: str, total: int) -> None:
        self._msg = message
        self._target = target_name
        self._total = total
        self._ok = 0
        self._fresh = 0
        self._failed = 0
        self._last_edit = 0.0

    async def __call__(self, done: int, total: int, ch: dict, status: str) -> None:
        if status == "ok":
            self._ok += 1
        elif status == "fresh":
            self._fresh += 1
        else:
            self._failed += 1

        now = time.monotonic()
        is_final = done == total
        if is_final or (now - self._last_edit) >= self.DEBOUNCE_SECS:
            self._last_edit = now
            try:
                await self._msg.edit_text(self._render(done), parse_mode="HTML")
            except Exception:
                pass  # non-fatal — rate limit or message unchanged

    def _render(self, done: int) -> str:
        pct = int(done / self._total * 100) if self._total else 100
        filled = pct // 10
        bar = "\u2588" * filled + "\u2591" * (10 - filled)
        return (
            f"\u23f3 Promoting <b>{self._target}</b>\n\n"
            f"{bar} {pct}%  ({done}/{self._total})\n\n"
            f"\u2705 Success: {self._ok}\n"
            f"\u23f3 Blocked (session fresh): {self._fresh}\n"
            f"\u274c Failed:  {self._failed}"
        )


# ── Keyboard helpers ──────────────────────────────────────────────────────────

def _retry_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="\U0001f504 Retry Blocked Channels",
                callback_data="retry_fresh",
            )],
            [InlineKeyboardButton(text="\u2716 Dismiss", callback_data="dismiss")],
        ]
    )


def _build_summary(
    target_name: str,
    success: int,
    fresh: int,
    hard_fail: int,
    failures: list,
    has_retryable: bool,
) -> str:
    lines = [
        "\U0001f389 <b>Done!</b>\n",
        f"Promoted <b>{target_name}</b>:",
        f"  \u2705 Success:  {success}",
        f"  \u23f3 Blocked:  {fresh}",
        f"  \u274c Failed:   {hard_fail}",
    ]
    if has_retryable:
        lines += [
            "",
            "\u23f3 <b>Why were some blocked?</b>",
            "Telegram restricts admin changes on recently-authenticated sessions.",
            "This lifts automatically ~24 h after your last login.",
            "Press <b>Retry Blocked Channels</b> once the cooldown expires.",
        ]
    if failures:
        lines.append("")
        lines.append("<b>Hard failures:</b>")
        for ch, err in failures[:20]:
            lines.append(f"  \u274c {ch['title']} \u2014 <i>{err}</i>")
        if len(failures) > 20:
            lines.append(f"  \u2026 and {len(failures) - 20} more (check logs)")
    return "\n".join(lines)


# ── /addadmin ─────────────────────────────────────────────────────────────────

@router.message(Command("addadmin"))
async def cmd_addadmin(
    message: Message,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    if not _is_owner(message.from_user.id):
        return

    if not await telethon.is_authorized():
        await message.answer("\u26a0\ufe0f Not logged in. Run /auth first.")
        return

    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "Usage: <code>/addadmin @username</code> or <code>/addadmin user_id</code>",
            parse_mode="HTML",
        )
        return

    target_input = parts[1].strip()
    status = await message.answer("\U0001f50d Resolving user\u2026")

    try:
        target = await telethon.resolve_user(target_input)
    except Exception as exc:
        logger.warning("resolve_user failed for %s: %s", target_input, exc)
        await status.edit_text(
            f"\u274c Could not resolve <code>{target_input}</code>\n<i>{exc}</i>",
            parse_mode="HTML",
        )
        return

    await status.edit_text("\U0001f4cb Fetching your channels\u2026")

    try:
        channels = await telethon.get_admin_channels()
    except Exception as exc:
        logger.error("get_admin_channels failed: %s", exc)
        await status.edit_text(
            f"\u274c Failed to fetch channels: <i>{exc}</i>",
            parse_mode="HTML",
        )
        return

    if not channels:
        await status.edit_text("\u274c No channels found where you are an admin.")
        return

    await state.set_state(AddAdmin.choosing_channels)
    await state.update_data(channels=channels, selected_channels=[], target=target)

    await status.edit_text(
        f"\U0001f464 Target: <b>{target['name']}</b>\n\n"
        f"\U0001f4cb <b>{len(channels)}</b> channel(s) available \u2014 tap to select:",
        reply_markup=build_channel_keyboard(channels, set()),
        parse_mode="HTML",
    )


# ── Toggle a single channel ───────────────────────────────────────────────────

@router.callback_query(AddAdmin.choosing_channels, F.data.startswith("toggle:"))
async def toggle_channel(callback: CallbackQuery, state: FSMContext) -> None:
    ch_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    selected: set = set(data.get("selected_channels", []))

    if ch_id in selected:
        selected.discard(ch_id)
    else:
        selected.add(ch_id)

    await state.update_data(selected_channels=list(selected))
    await callback.message.edit_reply_markup(
        reply_markup=build_channel_keyboard(data["channels"], selected)
    )
    await callback.answer()


# ── Select / Clear all ────────────────────────────────────────────────────────

@router.callback_query(AddAdmin.choosing_channels, F.data == "select_all")
async def select_all(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    selected = {ch["id"] for ch in data["channels"]}
    await state.update_data(selected_channels=list(selected))
    await callback.message.edit_reply_markup(
        reply_markup=build_channel_keyboard(data["channels"], selected)
    )
    await callback.answer(f"Selected all {len(selected)} channels")


@router.callback_query(AddAdmin.choosing_channels, F.data == "clear_all")
async def clear_all(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.update_data(selected_channels=[])
    await callback.message.edit_reply_markup(
        reply_markup=build_channel_keyboard(data["channels"], set())
    )
    await callback.answer("Cleared")


# ── Cancel ────────────────────────────────────────────────────────────────────

@router.callback_query(AddAdmin.choosing_channels, F.data == "cancel")
async def cancel_flow(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text("\u274c Cancelled.")
    await callback.answer()


# ── Confirm — kick off concurrent bulk promotion ──────────────────────────────

@router.callback_query(AddAdmin.choosing_channels, F.data == "confirm_channels")
async def confirm_channels(
    callback: CallbackQuery,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    data = await state.get_data()
    selected_ids: list = data.get("selected_channels", [])

    if not selected_ids:
        await callback.answer(
            "\u26a0\ufe0f Select at least one channel first!", show_alert=True
        )
        return

    channels: list = data["channels"]
    target: dict = data["target"]
    selected_channels = [ch for ch in channels if ch["id"] in selected_ids]
    total = len(selected_channels)

    await state.set_state(AddAdmin.processing)
    await callback.answer()
    await callback.message.edit_text(
        f"\u23f3 Promoting <b>{target['name']}</b>\n\n"
        f"\u2591\u2591\u2591\u2591\u2591\u2591\u2591\u2591\u2591\u2591 0%  (0/{total})\n\n"
        f"\u2705 Success: 0\n\u23f3 Blocked: 0\n\u274c Failed: 0",
        parse_mode="HTML",
        reply_markup=None,
    )

    reporter = _ProgressReporter(callback.message, target["name"], total)
    successes, retryable, failures = await telethon.add_admins_bulk(
        selected_channels, target, on_progress=reporter
    )

    has_retryable = bool(retryable)
    summary = _build_summary(
        target["name"],
        len(successes),
        len(retryable),
        len(failures),
        failures,
        has_retryable,
    )

    if has_retryable:
        await state.set_state(AddAdmin.waiting_for_retry)
        await state.update_data(retry_channels=retryable, target=target)
        await callback.message.edit_text(
            summary, parse_mode="HTML", reply_markup=_retry_keyboard()
        )
    else:
        await callback.message.edit_text(summary, parse_mode="HTML", reply_markup=None)
        await state.clear()


# ── Retry fresh-blocked channels ──────────────────────────────────────────────

@router.callback_query(AddAdmin.waiting_for_retry, F.data == "retry_fresh")
async def retry_fresh(
    callback: CallbackQuery,
    state: FSMContext,
    telethon: TelethonService,
) -> None:
    data = await state.get_data()
    retry_channels: list = data.get("retry_channels", [])
    target: dict = data["target"]

    if not retry_channels:
        await callback.answer("Nothing to retry.", show_alert=True)
        await state.clear()
        return

    await state.set_state(AddAdmin.processing)
    await callback.answer()
    await callback.message.edit_text(
        f"\U0001f504 Retrying <b>{len(retry_channels)}</b> blocked channel(s)\u2026",
        parse_mode="HTML",
        reply_markup=None,
    )

    reporter = _ProgressReporter(callback.message, target["name"], len(retry_channels))
    successes, still_retryable, failures = await telethon.add_admins_bulk(
        retry_channels, target, on_progress=reporter
    )

    has_retryable = bool(still_retryable)
    summary = _build_summary(
        target["name"],
        len(successes),
        len(still_retryable),
        len(failures),
        failures,
        has_retryable,
    )

    if has_retryable:
        await state.set_state(AddAdmin.waiting_for_retry)
        await state.update_data(retry_channels=still_retryable, target=target)
        await callback.message.edit_text(
            summary, parse_mode="HTML", reply_markup=_retry_keyboard()
        )
    else:
        await callback.message.edit_text(summary, parse_mode="HTML", reply_markup=None)
        await state.clear()


# ── Dismiss summary ───────────────────────────────────────────────────────────

@router.callback_query(AddAdmin.waiting_for_retry, F.data == "dismiss")
async def dismiss(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Dismissed")
