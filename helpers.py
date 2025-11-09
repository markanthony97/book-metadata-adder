import asyncio
import logging
import os
from pathlib import Path
from telethon import TelegramClient
from telethon.errors import (
    AuthKeyUnregisteredError, SecurityError, RPCError,
)

async def safe_connect(api_id, api_hash, session_name="downloader"):
    """
    Legacy connect with session recreation (kept for reference).
    Prefer make_client() with the desync watcher + watchdog instead.
    """
    client = TelegramClient(session_name, api_id, api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            print("🔑 Session not authorized, logging in...")
            await client.start()
    except (AuthKeyUnregisteredError, SecurityError, RPCError) as e:
        print(f"⚠️ Session corrupted ({type(e).__name__}), recreating...")
        try:
            await client.disconnect()
        except Exception:
            pass
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            os.remove(session_file)
            print(f"🧹 Deleted stale session: {session_file}")
        client = TelegramClient(session_name, api_id, api_hash)
        await client.start()
        print("✅ New session created successfully.")
    return client


def create_client(api_id: int, api_hash: str, session_name: str = "downloader") -> TelegramClient:
    """
    Ensure event loop safety and create a Telegram client.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    # system_version helps in some environments
    return TelegramClient(session_name, api_id, api_hash, system_version="13.5 iOS")


async def ensure_login(client: TelegramClient):
    """Ensure client login and session reuse."""
    if not await client.is_user_authorized():
        print("🔑 First-time login: please enter your phone number (e.g. +39XXXXXXXXX)")
        await client.start()
        print("✅ Session saved for future runs.")
    else:
        await client.connect()

# ───────────────────────────────────────────────────────────────
# 🧩 Log-based desync watcher (MTProto “old message ID” recovery)
# ───────────────────────────────────────────────────────────────

DESYNC_PATTERNS = (
    "Server sent a very old message with ID",
    "Too many messages had to be ignored consecutively",
)

# Use a global lazy lock so concurrent restart triggers don't overlap.
_restart_lock = None
def _get_restart_lock() -> asyncio.Lock:
    global _restart_lock
    if _restart_lock is None:
        # Create the lock bound to the current loop on first use
        _restart_lock = asyncio.Lock()
    return _restart_lock

def install_desync_watcher(client: TelegramClient, session_name: str, restart_coro):
    """
    Hooks into Telethon's internal logger and listens for desync messages.
    When triggered, deletes the session and calls `restart_coro()` to restart the pipeline.
    Uses thread-safe scheduling to avoid segfaults when the logger emits from other threads.
    """
    loop = asyncio.get_event_loop()
    tlog = logging.getLogger("telethon")
    tlog.setLevel(logging.WARNING)

    class _DesyncHandler(logging.Handler):
        def emit(self, record: logging.LogRecord):
            msg = record.getMessage()
            if any(p in msg for p in DESYNC_PATTERNS):
                # Thread-safe scheduling (logger may emit from non-main thread)
                asyncio.run_coroutine_threadsafe(
                    _do_restart(client, session_name, restart_coro, reason=msg),
                    loop
                )

    # Avoid duplicate handlers
    for h in list(tlog.handlers):
        if isinstance(h, _DesyncHandler):
            tlog.removeHandler(h)
    tlog.addHandler(_DesyncHandler())

async def _do_restart(client: TelegramClient, session_name: str, restart_coro, reason: str):
    lock = _get_restart_lock()
    async with lock:
        print(f"⚠️ Telethon desync detected: {reason}")
        try:
            await client.disconnect()
        except Exception:
            pass
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            os.remove(session_file)
            print(f"🧹 Deleted stale session {session_file}")
        print("♻️ Restarting pipeline...")
        await restart_coro()

async def watchdog(client: TelegramClient, session_name: str, restart_coro, check_every: int = 60):
    """
    Periodically checks if the client is still connected and authorized.
    If not, deletes session and triggers restart_coro().
    """
    try:
        while True:
            await asyncio.sleep(check_every)
            try:
                # is_connected() is synchronous, no await needed
                if not client.is_connected():
                    raise RuntimeError("Client disconnected")
                # is_user_authorized() is async, needs await
                if not await client.is_user_authorized():
                    raise RuntimeError("Client not authorized")
            except asyncio.CancelledError:
                # Normal shutdown - don't delete session
                raise
            except Exception as e:
                print(f"⚠️ Watchdog: {e} — restarting session")
                try:
                    await client.disconnect()
                except Exception:
                    pass
                sf = f"{session_name}.session"
                if os.path.exists(sf):
                    os.remove(sf)
                    print(f"🧹 Deleted {sf}")
                await restart_coro()
                break  # stop this watchdog; new client will spawn a new one
    except asyncio.CancelledError:
        # Watchdog cancelled during shutdown - exit gracefully without deleting session
        print("🐕 Watchdog stopped (normal shutdown)")
        pass

# ───────────────────────────────────────────────────────────────
# 🧩 Unified client factory
# ───────────────────────────────────────────────────────────────

async def make_client(api_id: int, api_hash: str, session_name="downloader",
                      restart_coro=None, enable_watchdog=True, watchdog_interval=60,
                      bot_token: str | None = None):
    """
    Create and connect a Telethon client, installing desync watcher and watchdog.
    Works with either user or bot credentials.
    """
    client = create_client(api_id, api_hash, session_name)
    await client.connect()

    if bot_token:
        print("🤖 Starting as bot...")
        await client.start(bot_token=bot_token)
    elif not await client.is_user_authorized():
        print("🔑 Logging in to Telegram user account…")
        await client.start()

    if callable(restart_coro):
        install_desync_watcher(client, session_name, restart_coro)
        if enable_watchdog:
            asyncio.create_task(watchdog(client, session_name, restart_coro, watchdog_interval))

    return client