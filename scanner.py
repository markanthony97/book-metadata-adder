import asyncio
from telethon import TelegramClient
from telethon.tl.types import MessageMediaDocument
import humanize
from helpers import create_client, ensure_login

async def estimate_channel_size(client: TelegramClient, channel_name: str):
    """
    Iterates through all messages in the given channel
    and estimates total file count and size of .pdf/.epub documents.
    """
    total_files = 0
    total_bytes = 0

    async for msg in client.iter_messages(channel_name):
        if isinstance(msg.media, MessageMediaDocument):
            if msg.file and msg.file.name and msg.file.name.endswith((".pdf", ".epub")):
                total_files += 1
                if msg.file.size:
                    total_bytes += msg.file.size

    print(f"📚 Found {total_files} files")
    print(f"💾 Estimated total size: {humanize.naturalsize(total_bytes)}")

async def run_scan(api_id: int, api_hash: str, channel_name: str):
    """
    High-level helper to perform the entire scan.
    """
    client = create_client(api_id, api_hash)
    async with client:
        await ensure_login(client)
        await estimate_channel_size(client, channel_name)
