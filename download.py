import asyncio
import os, re, json, requests
from pathlib import Path
from datetime import datetime
from telethon import TelegramClient, events
from telethon.tl.types import MessageMediaDocument
from config import load_config
from helpers import create_client, ensure_login, safe_connect
import pytz
import random
from aiohttp import ClientConnectorError
from telethon.errors import SecurityError, AuthKeyUnregisteredError, RPCError
from tqdm.asyncio import tqdm


# === METADATA HELPERS ===

def extract_title(filename: str) -> str:
    name = os.path.splitext(filename)[0]
    name = re.sub(r"[_\-\.]+", " ", name)
    name = re.sub(r"\b(\d{4}|ISBN\d*|[0-9]+)\b", "", name, flags=re.IGNORECASE)
    return name.strip()

def fetch_metadata_openlibrary(title: str):
    url = f"https://openlibrary.org/search.json?title={requests.utils.quote(title)}&limit=1"
    r = requests.get(url, timeout=10)
    if not r.ok or not r.json().get("docs"):
        return None
    doc = r.json()["docs"][0]
    return {
        "source": "openlibrary",
        "title": doc.get("title"),
        "author": ", ".join(doc.get("author_name", [])),
        "year": doc.get("first_publish_year"),
        "cover_url": f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg" if doc.get("cover_i") else None,
        "subjects": doc.get("subject", [])[:5],
    }

def fetch_metadata_googlebooks(title: str):
    url = f"https://www.googleapis.com/books/v1/volumes?q={requests.utils.quote(title)}"
    r = requests.get(url, timeout=10)
    if not r.ok:
        return None
    items = r.json().get("items")
    if not items:
        return None
    info = items[0]["volumeInfo"]
    return {
        "source": "googlebooks",
        "title": info.get("title"),
        "author": ", ".join(info.get("authors", [])),
        "year": info.get("publishedDate"),
        "cover_url": info.get("imageLinks", {}).get("thumbnail"),
        "description": info.get("description"),
    }

def get_book_metadata(filename: str):
    title = extract_title(filename)
    meta = fetch_metadata_openlibrary(title)
    if not meta:
        meta = fetch_metadata_googlebooks(title)
    return meta or {"title": title, "source": None}


async def async_retry(fn, retries=3, base_delay=2.0, jitter=0.5, on_fail=None):
    """
    Generic async retry wrapper with exponential backoff + jitter.
    """
    for attempt in range(1, retries + 1):
        try:
            return await fn()
        except Exception as e:
            if attempt == retries:
                if on_fail:
                    on_fail(e)
                raise
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0, jitter)
            print(f"⚠️  Attempt {attempt}/{retries} failed ({type(e).__name__}), retrying in {delay:.1f}s...")
            await asyncio.sleep(delay)

# === MANIFEST HANDLER ===

def load_manifest(manifest_path: Path) -> dict:
    if manifest_path.exists():
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_manifest_entry(manifest_path: Path, entry: dict):
    manifest = load_manifest(manifest_path)
    manifest[entry["filename"]] = entry
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)


# === CORE DOWNLOAD LOGIC ===

async def _download_message(msg, download_dir: Path, manifest_path: Path):
    """Download and enrich a single message document with retries."""
    total_size = msg.file.size or 0
    def callback(current, total):
        bar.n = current
        bar.total = total
        bar.refresh()
    filename = msg.file.name
    bar = tqdm(total=total_size, unit='B', unit_scale=True, desc=f"📥 Downloading: {filename[:40]}")

    # print(f"📥 Downloading: {filename}")

    # --- file download with retry ---
    async def do_download():
        return await msg.download_media(file=download_dir, progress_callback=callback)

    try:
        path = await async_retry(do_download, retries=4, base_delay=2)
    except Exception as e:
        print(f"❌ Failed to download {filename}: {e}")
        return
    # print(f"✅ Saved: {path}")

    # --- metadata lookup with retry ---
    async def get_meta():
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: get_book_metadata(filename))

    try:
        meta = await async_retry(get_meta, retries=3, base_delay=1)
    except Exception as e:
        print(f"⚠️ Metadata fetch failed for {filename}: {e}")
        meta = {"title": filename, "source": None}

    # --- metadata file ---
    meta_path = os.path.splitext(path)[0] + ".json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    # print(f"🧾 Metadata saved: {meta_path}")

    # --- cover fetch with retry ---
    cover_path = None
    if meta.get("cover_url"):
        cover_path = os.path.splitext(path)[0] + "_cover.jpg"

        async def do_cover():
            resp = requests.get(meta["cover_url"], timeout=10)
            if not resp.ok:
                raise ClientConnectorError(None, OSError("Cover fetch failed"))
            with open(cover_path, "wb") as imgf:
                imgf.write(resp.content)

        try:
            await async_retry(do_cover, retries=3, base_delay=2)
            # print(f"🖼️ Cover saved: {cover_path}")
        except Exception as e:
            print(f"⚠️ Cover fetch failed: {e}")

    # --- manifest entry ---
    entry = {
        "filename": filename,
        "path": str(path),
        "metadata_file": str(meta_path),
        "cover_file": str(cover_path) if cover_path else None,
        "size_bytes": msg.file.size,
        "message_id": msg.id,
        "date": msg.date.isoformat(),
        "title": meta.get("title"),
        "author": meta.get("author"),
        "source": meta.get("source"),
        "last_synced": datetime.now(tz=pytz.timezone("UTC")).isoformat()
    }
    save_manifest_entry(manifest_path, entry)

async def reconnect_on_security_error(api_id, api_hash, session_name, client_factory):
    """
    Wraps a TelegramClient connection to recover from Telethon
    'very old message ID' or 'Security error while unpacking...' issues.
    """
    while True:
        try:
            client = await client_factory(api_id, api_hash, session_name)
            return client
        except SecurityError as e:
            print(f"⚠️ SecurityError: {e} — Recreating session in 3s...")
        except AuthKeyUnregisteredError:
            print("⚠️ Auth key unregistered — recreating session...")
        except RPCError as e:
            if "AUTH_KEY_INVALID" in str(e).upper() or "SESSION_REVOKED" in str(e).upper():
                print(f"⚠️ RPC session error: {e} — resetting...")
            else:
                raise
        # remove session + sleep
        session_file = f"{session_name}.session"
        if os.path.exists(session_file):
            os.remove(session_file)
            print(f"🧹 Deleted stale session {session_file}")
        await asyncio.sleep(3)

async def download_existing_books(
    listen: bool = False,
    save_dir: str = "downloads",
    channel_name: str | None = None,
    concurrency: int = 4,            # 👈 new: how many files to download at once
):
    """
    Downloads all existing .pdf/.epub from the channel, in parallel (bounded by concurrency),
    resumes from manifest, and renews session automatically on corruption.
    """
    cfg = load_config()
    api_id, api_hash = cfg["api_id"], cfg["api_hash"]
    channel = channel_name or cfg["channel_name"]

    download_dir = Path(save_dir)
    download_dir.mkdir(exist_ok=True)
    manifest_path = download_dir / "manifest.json"
    manifest = load_manifest(manifest_path)
    known_files = set(manifest.keys())

    print(f"📘 Manifest loaded with {len(known_files)} known entries.")

    client = await reconnect_on_security_error(api_id, api_hash, "downloader", safe_connect)

    # shared lock to protect manifest writes
    manifest_lock = asyncio.Lock()
    semaphore = asyncio.Semaphore(concurrency)

    async def safe_download(msg):
        """Wrapper to control concurrency + manifest locking."""
        async with semaphore:
            try:
                filename = msg.file.name
                # double-check manifest inside lock
                async with manifest_lock:
                    if filename in load_manifest(manifest_path):
                        return
                await _download_message(msg, download_dir, manifest_path)
            except Exception as e:
                print(f"⚠️ Error downloading {msg.file.name}: {e}")

    async with client:
        print(f"📡 Scanning and downloading books from channel: {channel}")
        print(f"💾 Saving into: {download_dir} | concurrency={concurrency}")

        tasks = []
        async for msg in client.iter_messages(channel):
            if isinstance(msg.media, MessageMediaDocument):
                if msg.file and msg.file.name and msg.file.name.endswith((".pdf", ".epub")):
                    filename = msg.file.name
                    if filename in known_files:
                        continue
                    tasks.append(asyncio.create_task(safe_download(msg)))

        if tasks:
            await asyncio.gather(*tasks)
            print(f"📚 Completed {len(tasks)} concurrent downloads.")
        else:
            print("✅ No new files to download.")

        # Optional live listening mode (same pattern)
        if listen:
            print("🔔 Listening for new uploads...")

            @client.on(events.NewMessage(chats=channel))
            async def handler(event):
                if event.message.document:
                    filename = event.message.file.name or ""
                    if filename.endswith((".pdf", ".epub")):
                        async with manifest_lock:
                            if filename in load_manifest(manifest_path):
                                return
                        await safe_download(event.message)

            await client.run_until_disconnected()
        else:
            print("✅ Exiting (no listening mode enabled).")
