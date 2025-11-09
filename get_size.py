from telethon import TelegramClient
from telethon.tl.types import MessageMediaDocument
import humanize
import configparser
import asyncio

config = configparser.ConfigParser()
config.read("telegram.conf", encoding="utf-8")

API_ID = config["DEFAULT"]["API_ID"]
API_HASH = config["DEFAULT"]["API_HASH"]
CHANNEL_NAME = config["DEFAULT"]["CHANNEL_NAME"]
SESSION_FILE = "scan_session"

# 🔧 Ensure event loop exists (Python 3.11+ safety)
try:
    asyncio.get_running_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

client = TelegramClient("scan_session", API_ID, API_HASH)


async def ensure_login():
    """
    Logs in automatically if not yet authenticated.
    It will save a local session file after first login.
    """
    if not await client.is_user_authorized():
        print("First-time login: please enter your phone number (e.g. +39XXXXXXXXX)")
        await client.start()  # will ask for phone+code once
        print("✅ Session saved. Future runs won’t ask for login.")
    else:
        await client.connect()

async def estimate_channel_size():
    total_files = 0
    total_bytes = 0

    async for msg in client.iter_messages(CHANNEL_NAME):
        if isinstance(msg.media, MessageMediaDocument):
            if msg.file and msg.file.name and msg.file.name.endswith((".pdf", ".epub")):
                total_files += 1
                if msg.file.size:
                    total_bytes += msg.file.size

    print(f"Found {total_files} files")
    print(f"Estimated total size: {humanize.naturalsize(total_bytes)}")

async def main():
    await ensure_login()
    await estimate_channel_size()

if __name__ == "__main__":
    with client:
        client.loop.run_until_complete(estimate_channel_size())
