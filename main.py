#!/usr/bin/env python3
import argparse
import asyncio
import sys
import time
import gc

from config import load_config
from scanner import run_scan
from download import download_existing_books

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
            concurrency=args.concurrency,
            force=args.force,
            rescan=args.rescan,
            verify_hash=args.verify_hash,
        )

# ────────────────────────────────────────────────
# CLI entry
# ────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Telegram Channel Book Scanner/Downloader")
    parser.add_argument("mode", choices=["scan", "download"])
    parser.add_argument("--listen", action="store_true",
                        help="Keep listening for new files after initial download.")
    parser.add_argument("--save-dir", default="downloads",
                        help="Directory where books, metadata, and manifest.json will be saved.")
    parser.add_argument("--channel", default=None,
                        help="Override channel name (if not using the one in telegram.conf).")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="Number of concurrent downloads (default: 1).")
    parser.add_argument("--force", action="store_true",
                        help="Force re-download even if the file already exists and is intact.")
    parser.add_argument("--rescan", action="store_true",
                        help="Rescan entire channel history (ignore last_msg_id checkpoint).")
    parser.add_argument("--verify-hash", action="store_true",
                        help="Compute and verify SHA256 hash for integrity check.")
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
