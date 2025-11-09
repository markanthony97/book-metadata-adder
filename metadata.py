import os
import re
import json
import requests
import asyncio
from pathlib import Path
from urllib.parse import quote

def extract_title(filename: str) -> str:
    name = os.path.splitext(filename)[0]
    name = re.sub(r"[_\-\.]+", " ", name)
    name = re.sub(r"\b(\d{4}|ISBN\d*|[0-9]+)\b", "", name, flags=re.IGNORECASE)
    return name.strip()

def fetch_metadata_openlibrary(title: str):
    url = f"https://openlibrary.org/search.json?title={quote(title)}&limit=1"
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
    url = f"https://www.googleapis.com/books/v1/volumes?q={quote(title)}"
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


def build_metadata_for_folder(source_dir: str, output_manifest: str):
    """
    Scans all PDF/EPUB files in a folder, fetches metadata and cover images,
    and creates a manifest.json similar to the downloader.
    """
    src = Path(source_dir)
    if not src.exists():
        raise FileNotFoundError(f"Folder not found: {src}")

    manifest = {}
    for file in src.glob("**/*"):
        if file.suffix.lower() not in (".pdf", ".epub"):
            continue

        print(f"📘 Processing {file.name} ...")
        meta = get_book_metadata(file.name)
        entry = {
            "filename": file.name,
            "path": str(file.resolve()),
            "title": meta.get("title"),
            "author": meta.get("author"),
            "year": meta.get("year"),
            "source": meta.get("source"),
            "cover_url": meta.get("cover_url"),
        }

        # Try to download cover image
        if meta.get("cover_url"):
            cover_path = file.with_name(file.stem + "_cover.jpg")
            try:
                r = requests.get(meta["cover_url"], timeout=10)
                if r.ok:
                    with open(cover_path, "wb") as f:
                        f.write(r.content)
                    entry["cover_file"] = str(cover_path)
                    print(f"🖼️  Cover saved: {cover_path.name}")
            except Exception as e:
                print(f"⚠️  Cover fetch failed: {e}")

        manifest[file.name] = entry

    # Save manifest
    out_path = Path(output_manifest)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"✅ Manifest written to {out_path.resolve()} (total {len(manifest)} entries)")


async def build_metadata_for_folder_async(source_dir: str, output_manifest: str, concurrency: int = 10):
    """
    Async version of build_metadata_for_folder with concurrency control.
    Scans all PDF/EPUB files in a folder, fetches metadata and cover images concurrently,
    and creates a manifest.json similar to the downloader.

    Args:
        source_dir: Directory containing PDF/EPUB files
        output_manifest: Output manifest file path
        concurrency: Max concurrent metadata fetches (default: 10)
    """
    src = Path(source_dir)
    if not src.exists():
        raise FileNotFoundError(f"Folder not found: {src}")

    # Collect all PDF/EPUB files
    files = [f for f in src.glob("**/*") if f.suffix.lower() in (".pdf", ".epub")]

    if not files:
        print(f"⚠️  No PDF/EPUB files found in {src}")
        return

    print(f"📚 Found {len(files)} files to process with concurrency={concurrency}")

    semaphore = asyncio.Semaphore(concurrency)
    manifest = {}
    manifest_lock = asyncio.Lock()

    async def process_file(file: Path):
        """Process a single file: fetch metadata and cover."""
        async with semaphore:
            try:
                print(f"📘 Processing {file.name} ...")

                # Fetch metadata in executor (blocking I/O)
                loop = asyncio.get_event_loop()
                meta = await loop.run_in_executor(None, get_book_metadata, file.name)

                entry = {
                    "filename": file.name,
                    "path": str(file.resolve()),
                    "title": meta.get("title"),
                    "author": meta.get("author"),
                    "year": meta.get("year"),
                    "source": meta.get("source"),
                    "cover_url": meta.get("cover_url"),
                }

                # Try to download cover image
                cover_path = None
                if meta.get("cover_url"):
                    cover_path = file.with_name(file.stem + "_cover.jpg")
                    try:
                        # Download cover in executor (blocking I/O)
                        def download_cover():
                            r = requests.get(meta["cover_url"], timeout=10)
                            if r.ok:
                                with open(cover_path, "wb") as f:
                                    f.write(r.content)
                                return True
                            return False

                        success = await loop.run_in_executor(None, download_cover)
                        if success:
                            entry["cover_file"] = str(cover_path)
                            print(f"   🖼️  Cover saved: {cover_path.name}")
                    except Exception as e:
                        print(f"   ⚠️  Cover fetch failed: {e}")

                # Add to manifest (thread-safe)
                async with manifest_lock:
                    manifest[file.name] = entry

                print(f"   ✅ {meta.get('title', file.name)}")

            except Exception as e:
                print(f"   ❌ Error processing {file.name}: {e}")

    # Process all files concurrently
    tasks = [process_file(f) for f in files]
    await asyncio.gather(*tasks, return_exceptions=True)

    # Save manifest
    out_path = Path(output_manifest)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print(f"✅ Manifest written to {out_path.resolve()} (total {len(manifest)} entries)")
