import os

from dotenv import load_dotenv

load_dotenv()  # no-op if .env is absent (Docker passes vars via env_file)


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Required environment variable '{name}' is not set.")
    return value


class _Settings:
    # Telegram Bot API
    BOT_TOKEN: str = _require("BOT_TOKEN")

    # Telegram MTProto (my.telegram.org)
    API_ID: int = int(_require("API_ID"))
    API_HASH: str = _require("API_HASH")

    # Access control — only this Telegram user ID can operate the bot
    ALLOWED_USER_ID: int = int(_require("ALLOWED_USER_ID"))

    # Telethon session file path (override to /app/sessions/user_session in Docker)
    SESSION_NAME: str = os.getenv("SESSION_NAME", "user_session")


settings = _Settings()
