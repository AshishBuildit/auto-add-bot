from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def build_channel_keyboard(
    channels: list[dict],
    selected_ids: set[int],
) -> InlineKeyboardMarkup:
    """Build a toggle-checkbox inline keyboard for channel selection.

    Each channel row shows ✅ or ☐ based on whether its id is in *selected_ids*.
    A bottom action row allows Select-All / Clear-All, followed by Confirm / Cancel.
    """
    buttons: list[list[InlineKeyboardButton]] = []

    for ch in channels:
        mark = "✅" if ch["id"] in selected_ids else "☐"
        buttons.append(
            [
                InlineKeyboardButton(
                    text=f"{mark} {ch['title']}",
                    callback_data=f"toggle:{ch['id']}",
                )
            ]
        )

    # Bulk-action row
    buttons.append(
        [
            InlineKeyboardButton(text="✅ Select All", callback_data="select_all"),
            InlineKeyboardButton(text="🗑 Clear All", callback_data="clear_all"),
        ]
    )

    # Confirm / Cancel row
    buttons.append(
        [
            InlineKeyboardButton(text="Confirm ➡️", callback_data="confirm_channels"),
            InlineKeyboardButton(text="✖ Cancel", callback_data="cancel"),
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=buttons)
