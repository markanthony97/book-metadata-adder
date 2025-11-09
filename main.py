#!/usr/bin/env python3
import argparse
import asyncio
import sys
import time
import gc

from config import load_config
from scanner import run_scan
from download import download_existing_books
from metadata import build_metadata_for_folder_async, build_metadata_for_folder

# ────────────────────────────────────────────────
# 🧠 Event loop setup — cross-platform & safe
# ────────────────────────────────────────────────
def ensure_stable_event_loop():
    """Ensures a safe event loop policy (macOS-safe)."""
    if sys.platform == "darwin":
        try:
            policy = asyncio.SelectorEventLoopPolicy()
            asyncio.set_event_loop_policy(policy)
            print("🍏 macOS selector loop enabled (Telethon-safe)")
        except Exception as e:
            print(f"⚠️ Event loop setup failed: {e}")

# ────────────────────────────────────────────────
# Async main
# ────────────────────────────────────────────────
async def _main_async(args, cfg):
    if args.mode == "scan":
        await run_scan(cfg["api_id"], cfg["api_hash"], args.channel or cfg["channel_name"])
    elif args.mode == "download":
        await download_existing_books(
            listen=args.listen,
            save_dir=args.save_dir,
            channel_name=args.channel,
            concurrency=args.concurrency if args.concurrency is not None else 1,
            force=args.force,
            rescan=args.rescan,
            verify_hash=args.verify_hash,
            fetch_metadata=args.metadata,
        )
    elif args.mode == "metadata":
        # Metadata command uses async version with concurrency control
        metadata_concurrency = args.concurrency if args.concurrency is not None else 10
        await build_metadata_for_folder_async(
            args.source_dir,
            args.output,
            concurrency=metadata_concurrency
        )

# ────────────────────────────────────────────────
# CLI entry
# ────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Telegram Channel Book Scanner/Downloader")
    parser.add_argument("mode", choices=["scan", "download", "metadata"],
                        help="Mode: scan (estimate channel size), download (download files), metadata (enrich existing files)")

    # Download mode arguments
    parser.add_argument("--listen", action="store_true",
                        help="[download] Keep listening for new files after initial download.")
    parser.add_argument("--save-dir", default="downloads",
                        help="[download] Directory where books, metadata, and manifest.json will be saved.")
    parser.add_argument("--channel", default=None,
                        help="[download/scan] Override channel name (if not using the one in telegram.conf).")
    parser.add_argument("--concurrency", type=int, default=None,
                        help="[download/metadata] Number of concurrent operations (download default: 1, max: 5; metadata default: 10).")
    parser.add_argument("--force", action="store_true",
                        help="[download] Force re-download even if the file already exists and is intact.")
    parser.add_argument("--rescan", action="store_true",
                        help="[download] Rescan entire channel history (ignore last_msg_id checkpoint).")
    parser.add_argument("--verify-hash", action="store_true",
                        help="[download] Compute and verify SHA256 hash for integrity check.")
    parser.add_argument("--metadata", action="store_true",
                        help="[download] Fetch book metadata (title, author, cover) from OpenLibrary/Google Books.")

    # Metadata mode arguments
    parser.add_argument("--source-dir", default="downloads",
                        help="[metadata] Directory containing PDF/EPUB files to process.")
    parser.add_argument("--output", default="manifest.json",
                        help="[metadata] Output manifest file path.")

    args = parser.parse_args()

    cfg = load_config()
    ensure_stable_event_loop()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(_main_async(args, cfg))
    except KeyboardInterrupt:
        print("\n⚠️  Keyboard interrupt received! Stopping gracefully...")
        print("💾 Manifest has been saved with current progress.")
    finally:
        # Defensive cleanup
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        try:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        except Exception:
            pass
        gc.collect()
        time.sleep(0.3)
        loop.close()
        print("👋 Event loop closed cleanly. Bye!")

if __name__ == "__main__":
    main()
