import argparse, asyncio
from config import load_config
from scanner import run_scan
from download import download_existing_books

def main():
    parser = argparse.ArgumentParser(description="Telegram Channel Book Scanner/Downloader")
    parser.add_argument(
        "mode",
        choices=["scan", "download"],
        help="Choose 'scan' to estimate total size or 'download' to fetch all books."
    )
    parser.add_argument("--listen", action="store_true",
                        help="Keep listening for new files after initial download.")
    parser.add_argument("--save-dir", default="downloads",
                        help="Directory where books, metadata, and manifest.json will be saved.")
    parser.add_argument("--channel", default=None,
                        help="Override channel name (if not using the one in telegram.conf).")
    args = parser.parse_args()
    cfg = load_config()

    if args.mode == "scan":
        asyncio.run(run_scan(cfg["api_id"], cfg["api_hash"], args.channel or cfg["channel_name"]))
    elif args.mode == "download":
        asyncio.run(download_existing_books(
            listen=args.listen,
            save_dir=args.save_dir,
            channel_name=args.channel
        ))

if __name__ == "__main__":
    main() # /Volumes/Seagate4-1/books