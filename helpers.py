import asyncio
import os, re, json, requests
from pathlib import Path
from telethon import TelegramClient
from telethon.errors import (
    AuthKeyUnregisteredError, SecurityError, RPCError,
)

async def safe_connect(api_id, api_hash, session_name="downloader"):
    """
    Connects to Telegram, automatically recreating a broken session if needed.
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
            client.disconnect()
        except Exception:
            pass
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            os.remove(session_file)
            print(f"🧹 Deleted stale session: {session_file}")
        # Create new client & relogin
        client = TelegramClient(session_name, api_id, api_hash)
        await client.start()
        print("✅ New session created successfully.")
    return client

def create_client(api_id: int, api_hash: str, session_name: str = "downloader") -> TelegramClient:
    """Ensure event loop safety and create a Telegram client."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())
    return TelegramClient(session_name, api_id, api_hash)

async def ensure_login(client: TelegramClient):
    """Ensure client login and session reuse."""
    if not await client.is_user_authorized():
        print("🔑 First-time login: please enter your phone number (e.g. +39XXXXXXXXX)")
        await client.start()
        print("✅ Session saved for future runs.")
    else:
        await client.connect()