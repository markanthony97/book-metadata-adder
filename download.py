import asyncio
import os, re, json, requests
from pathlib import Path
from datetime import datetime
from telethon import events
from telethon.tl.types import MessageMediaDocument
from helpers import make_client
import pytz
import random
from aiohttp import ClientConnectorError
from telethon.errors import SecurityError, AuthKeyUnregisteredError, RPCError
from tqdm.asyncio import tqdm

# Global download semaphore - will be set based on concurrency parameter
# Protects against Telethon internal state issues during concurrent downloads
_TELETHON_DOWNLOAD_LOCK = None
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

def load_manifest(path: Path):
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_manifest(path: Path, manifest: dict):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    tmp.replace(path)

import hashlib

async def download_existing_books(
    listen: bool = False,
    save_dir: str = "downloads",
    channel_name: str | None = None,
    concurrency: int = 1,
    force: bool = False,
    rescan: bool = False,
    verify_hash: bool = False,
):
    """
    Downloads all .pdf/.epub from the channel.
    Options:
      - force: re-download even if file exists.
      - rescan: ignore last_msg_id checkpoint and read full history.
      - verify_hash: compute SHA256 to ensure file integrity.
    """
    from config import load_config
    from helpers import make_client
    from telethon.tl.types import MessageMediaDocument
    from telethon import events

    cfg = load_config()
    api_id, api_hash = cfg["api_id"], cfg["api_hash"]
    channel = channel_name or cfg["channel_name"]

    download_dir = Path(save_dir)
    download_dir.mkdir(exist_ok=True)
    manifest_path = download_dir / "manifest.json"

    # Cap concurrency to prevent Telethon internal state issues
    # Testing shows that 5 concurrent downloads is safe; higher values may cause segfaults
    safe_concurrency = min(concurrency, 5)
    if concurrency > 5:
        print(f"⚠️  Concurrency capped at 5 (requested: {concurrency}) to prevent Telethon issues")

    # Initialize global download semaphore
    global _TELETHON_DOWNLOAD_LOCK
    _TELETHON_DOWNLOAD_LOCK = asyncio.Semaphore(safe_concurrency)

    # Use a while loop to handle restarts without recursion
    while True:
        manifest = load_manifest(manifest_path)
        known_files = set(manifest.get("files", {}).keys())

        last_msg_id = manifest.get("last_msg_id", 0)
        if rescan:
            print("🔁 Rescan mode active — ignoring last_msg_id checkpoint.")
            last_msg_id = 0

        print(f"📘 Manifest loaded with {len(known_files)} known files.")
        print(f"↩️  Starting from message ID: {last_msg_id or 'start'}")

        restart_event = asyncio.Event()

        async def restart_pipeline():
            if not restart_event.is_set():
                print("🧯 Restart requested — draining in-flight downloads…")
                restart_event.set()

        client = await make_client(
            api_id, api_hash, "downloader",
            restart_coro=restart_pipeline,
            enable_watchdog=True,
            watchdog_interval=120
        )

        manifest_lock = asyncio.Lock()

        # Utility for optional SHA256
        def compute_sha256(path: Path) -> str:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    h.update(chunk)
            return h.hexdigest()

        # ────────────────────────────────────────────────
        async def safe_download(msg):
            nonlocal manifest
            try:
                filename = msg.file.name
                target_path = download_dir / filename
                expected_size = msg.file.size or 0

                if not force:
                    # Skip if already downloaded and intact
                    if filename in manifest.get("files", {}):
                        entry = manifest["files"][filename]
                        if target_path.exists() and target_path.stat().st_size == entry.get("size", 0):
                            print(f"⏭️  Skipping intact (in manifest): {filename}")
                            return
                    if target_path.exists():
                        size = target_path.stat().st_size
                        if expected_size and abs(size - expected_size) < 1024:
                            print(f"⏭️  Skipping intact on disk: {filename}")
                            return

                def callback(current, total):
                    bar.n = current
                    bar.total = total
                    bar.refresh()

                total_size = msg.file.size or 0
                bar = tqdm(total=total_size, unit='B', unit_scale=True, desc=f"📥 Downloading: {filename[:40]}")

                # Download with semaphore and shield protection
                # No retry wrapper - restart mechanism and manifest handle failures
                async with _TELETHON_DOWNLOAD_LOCK:
                    # Small sleep to give event loop breath; avoids race with TCP cleanup
                    await asyncio.sleep(0)
                    path = await asyncio.shield(
                        msg.download_media(file=target_path, progress_callback=callback)
                    )

                # Post-download checks
                size = target_path.stat().st_size if target_path.exists() else 0
                integrity_ok = (not expected_size) or (abs(size - expected_size) < 1024)
                hash_value = compute_sha256(target_path) if verify_hash and target_path.exists() else None

                async with manifest_lock:
                    manifest.setdefault("files", {})[filename] = {
                        "id": msg.id,
                        "date": str(msg.date),
                        "size": size,
                        "hash": hash_value,
                        "status": "downloaded" if integrity_ok else "corrupted",
                    }
                    manifest["last_msg_id"] = msg.id
                    save_manifest(manifest_path, manifest)

                if integrity_ok:
                    if verify_hash:
                        print(f"   SHA256: {hash_value}")
                else:
                    print(f"⚠️ Size mismatch for {filename} ({size}/{expected_size})")

            except asyncio.CancelledError:
                print(f"⏹️  Cancelled safely: {getattr(msg.file, 'name', 'unknown')}")
                raise
            except Exception as e:
                print(f"⚠️ Error downloading {getattr(msg.file, 'name', 'unknown')}: {e}")

        # ────────────────────────────────────────────────
        try:
            async with client:
                print(f"📡 Downloading from {channel} → {download_dir} (concurrency={safe_concurrency})")

                download_tasks = []
                offset = last_msg_id or 0

                async for msg in client.iter_messages(channel, offset_id=offset, reverse=True):
                    if restart_event.is_set():
                        break
                    if isinstance(msg.media, MessageMediaDocument):
                        if msg.file and msg.file.name and msg.file.name.endswith((".pdf", ".epub")):
                            # Create task for concurrent download
                            task = asyncio.create_task(safe_download(msg))
                            download_tasks.append(task)

                            # Prevent unbounded task accumulation - clean up completed tasks
                            download_tasks = [t for t in download_tasks if not t.done()]

                if restart_event.is_set():
                    # Cancel all pending/in-progress download tasks
                    if download_tasks:
                        print(f"⚠️  Cancelling {len(download_tasks)} pending download tasks...")
                        for task in download_tasks:
                            task.cancel()
                        # Wait for cancellations to complete
                        await asyncio.gather(*download_tasks, return_exceptions=True)

                    print("♻️  Restarting session after cleanup...")
                    try:
                        await client.disconnect()
                    except Exception as e:
                        print(f"⚠️  Error during disconnect (ignoring): {e}")
                        # If session is corrupted, delete it
                        if "no such table" in str(e).lower() or "sqlite" in str(e).lower():
                            session_file = "downloader.session"
                            if os.path.exists(session_file):
                                os.remove(session_file)
                                print(f"🧹 Deleted corrupted session {session_file}")
                    # Continue the while loop to restart
                    continue

                # Wait for all remaining downloads to complete (normal flow)
                if download_tasks:
                    print(f"⏳ Waiting for {len(download_tasks)} remaining downloads to complete...")
                    await asyncio.gather(*download_tasks, return_exceptions=True)

                if listen:
                    print("🔔 Listening for new uploads...")
                    @client.on(events.NewMessage(chats=channel))
                    async def handler(event):
                        if event.message.document:
                            filename = event.message.file.name or ""
                            if filename.endswith((".pdf", ".epub")):
                                await safe_download(event.message)
                    await client.run_until_disconnected()
                else:
                    print("✅ Exiting (no listening mode enabled).")

                # Break out of while loop when done
                break

        except KeyboardInterrupt:
            print("\n🛑 Interrupt received - waiting for in-flight downloads to complete...")
            # asyncio.shield protects downloads, so they'll finish
            # manifest is already being saved after each download
            raise  # Re-raise to propagate to main.py
