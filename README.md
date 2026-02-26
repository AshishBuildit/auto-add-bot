# Auto-Add Admin Bot

A personal Telegram bot that lets you bulk-promote any user or bot to admin (with all permissions) across any number of your channels — using a tap-to-select inline UI.

Built with **Python 3.12+**, **aiogram 3.x** (bot UI / FSM), and **Telethon** (MTProto).

---

## Features

- **In-bot authentication** — full phone + OTP + 2FA login flow inside the bot, no terminal interaction needed
- **All your channels listed** — fetched concurrently (semaphore-controlled) so even 1000+ channels load quickly
- **Toggle-checkbox multi-select** — per-channel ✅/☐ toggle, Select All, Clear All, Cancel
- **Concurrent bulk promotion** — all selected channels processed in parallel (default concurrency: 8), not one-by-one
- **Live progress bar** — debounced edits every ~2 s so you never hit Telegram's rate limit
- **Flood-wait retry** — automatically waits and retries if Telegram returns `FloodWaitError`
- **Fresh-session handling** — if your session is <24 h old, blocked channels are queued and shown a **Retry** button
- **Hard-failure details** — non-retryable errors shown in the summary (capped at 20 to avoid message overflow)
- **Owner-only access** — all commands silently ignored for any user ID other than `ALLOWED_USER_ID`
- **No terminal prompts** — safe to deploy headlessly on a VPS or in Docker from day one

---

## Quick Start (local)

### 1. Prerequisites

- Python 3.12+
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- `api_id` + `api_hash` from [my.telegram.org](https://my.telegram.org/apps)
- Your Telegram numeric user ID (get it from [@userinfobot](https://t.me/userinfobot))

### 2. Install

```bash
git clone <repo-url> auto-add-bot
cd auto-add-bot
pip install -r requirements.txt
```

### 3. Configure

```bash
cp .env.example .env
# Edit .env and fill in all 4 values
```

| Variable | Description |
|---|---|
| `BOT_TOKEN` | Bot token from BotFather |
| `API_ID` | Telegram app ID from my.telegram.org |
| `API_HASH` | Telegram app hash from my.telegram.org |
| `ALLOWED_USER_ID` | Your numeric Telegram user ID |
| `SESSION_NAME` | Session file path (default: `user_session`) |

### 4. Run

```bash
python main.py
```

### 5. Authenticate

Open the bot in Telegram and run:

```
/auth
```

The bot will ask for your phone number → OTP code → 2FA password (if enabled).  
This creates a `user_session.session` file. On subsequent starts the session is reused automatically.

### 6. Use

```
/addadmin @some_bot_or_user
```

Select channels, confirm, done.

---

## Docker / VPS Deployment

### 1. Prepare the server

```bash
# On your VPS
sudo apt update && sudo apt install -y docker.io docker-compose-plugin
```

### 2. Copy files

```bash
# From your local machine
scp -r auto-add-bot/ user@your-vps:/opt/auto-add-bot
ssh user@your-vps
cd /opt/auto-add-bot
cp .env.example .env && nano .env   # fill in your values
```

### 3. Authenticate (first time only)

If you already have a `.session` file from local setup, copy it into the volume directory before starting:

```bash
# Option A: copy existing session file from local
scp user_session.session user@your-vps:/opt/auto-add-bot/

# Then on the VPS — pre-populate the named volume:
docker compose run --rm -v $(pwd)/user_session.session:/app/sessions/user_session.session bot python -c "print('session copied')"
```

Or simply start the bot and run `/auth` in Telegram — no session file needed:

```bash
docker compose up -d
```

### 4. Start (and keep running)

```bash
docker compose up -d          # start in background
docker compose logs -f        # tail logs
docker compose down           # stop
docker compose pull && docker compose up -d --build   # update
```

### Docker details

| Setting | Value |
|---|---|
| Restart policy | `unless-stopped` (survives reboots) |
| Session storage | Named Docker volume `sessions` (persists across rebuilds) |
| CPU limit | 0.5 cores |
| Memory limit | 256 MB |
| Grace period | 15 s (lets async cleanup finish before SIGKILL) |
| Log rotation | 10 MB × 3 files |

---

## Project Structure

```
auto-add-bot/
├── .env.example                ← template — copy to .env
├── .gitignore
├── .dockerignore
├── requirements.txt
├── Dockerfile                  ← multi-stage, non-root user
├── docker-compose.yml          ← VPS-ready: limits, volumes, log rotation
├── config.py                   ← reads .env, fails fast on missing vars
├── main.py                     ← entry point, clean shutdown
├── services/
│   └── telegram_client.py      ← TelethonService: auth, channel list, bulk promote
└── bot/
    ├── states.py                ← Auth FSM + AddAdmin FSM
    ├── middlewares.py           ← injects TelethonService into handlers
    ├── keyboards/
    │   └── channel_kb.py        ← toggle-checkbox keyboard builder
    └── handlers/
        ├── auth.py              ← /auth, /cancel + phone/OTP/2FA flow
        ├── start.py             ← /start /help
        └── add_admin.py        ← /addadmin, toggles, confirm, retry, dismiss
```

---

## Bot Commands

| Command | Description |
|---|---|
| `/start` or `/help` | Show status and command list |
| `/auth` | Log in with your Telegram account (phone → OTP → 2FA) |
| `/addadmin @user` | Start the bulk admin promotion flow |
| `/cancel` | Abort current auth flow |

---

## Troubleshooting

### "Session too fresh" / `FRESH_CHANGE_ADMINS_FORBIDDEN`
Telegram prevents admin changes for ~24 h after a fresh login. Affected channels are queued automatically — press **🔄 Retry Blocked Channels** in the bot message the next day.

### Bot doesn't respond
- Confirm `ALLOWED_USER_ID` matches your actual Telegram user ID (use [@userinfobot](https://t.me/userinfobot))
- Check `docker compose logs` for errors

### `api_id`/`api_hash` issues
Get them from [my.telegram.org](https://my.telegram.org/apps) — log in, go to **API development tools**, create an app.

### Session file lost after Docker rebuild
The session is stored in a named Docker volume (`sessions`), not in the container image, so it survives rebuilds. If you deleted the volume by mistake, just run `/auth` again.

---

## Security Notes

- The `.env` file contains sensitive credentials — **never commit it to git** (already in `.gitignore`)
- The bot only responds to `ALLOWED_USER_ID` — all other users are silently ignored
- The Docker container runs as a non-root user (`botuser`, uid 1000)
- The `.session` file grants full access to your Telegram account — keep it private
