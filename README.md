# Telegram Book Downloader

A robust, concurrent downloader for PDF and EPUB books from Telegram channels with optional metadata enrichment.

[🇮🇹 Versione Italiana](README.it.md)

## Features

- 📥 **Concurrent Downloads**: Download up to 5 files simultaneously
- 📚 **Metadata Enrichment**: Automatically fetch book information and covers from OpenLibrary and Google Books
- 🔄 **Smart Resuming**: Checkpoint-based downloading - resumes where you left off
- 🛡️ **Automatic Recovery**: Handles connection issues and session errors automatically
- ⚡ **Fast Metadata Processing**: Process existing files with 10x speed improvement
- 🎯 **Selective Operations**: Force re-download, verify hashes, or skip existing files
- 📊 **Progress Tracking**: Real-time progress bars and detailed logging

## Requirements

- Python 3.10 or higher
- Telegram API credentials (API ID and Hash)
- Internet connection

## Installation

1. **Clone or download this repository**

2. **Install dependencies**:
```bash
pip install telethon tqdm requests pytz
```

3. **Get Telegram API credentials**:
   - Visit https://my.telegram.org
   - Log in with your phone number
   - Go to "API development tools"
   - Create an application
   - Note your `API_ID` and `API_HASH`

## Configuration

Create a `telegram.conf` file in the project directory:

```ini
[DEFAULT]
API_ID=12345678
API_HASH=your_api_hash_here
CHANNEL_NAME=your_channel_name
```

Replace with your actual values:
- `API_ID`: The numeric ID from my.telegram.org
- `API_HASH`: The hash string from my.telegram.org
- `CHANNEL_NAME`: The Telegram channel to download from (e.g., `@bookschannel`)

**Example**: See `telegram_example.conf` for a template.

## Usage

### 1. Scan a Channel

Check how many files are available and estimate the total size:

```bash
python main.py scan
```

### 2. Download Books

**Basic download** (1 file at a time):
```bash
python main.py download
```

**Fast download** (3 files concurrently):
```bash
python main.py download --concurrency 3
```

**Download with metadata** (book info + covers):
```bash
python main.py download --metadata --concurrency 3
```

**Listen for new files** (stays running):
```bash
python main.py download --listen
```

### 3. Enrich Existing Files

Add metadata to files you've already downloaded:

```bash
python main.py metadata --source-dir downloads
```

Fast processing (20 files at once):
```bash
python main.py metadata --source-dir downloads --concurrency 20
```

## Command Reference

### Download Mode

```bash
python main.py download [OPTIONS]
```

**Options**:
- `--save-dir DIR`: Download directory (default: `downloads`)
- `--concurrency N`: Number of concurrent downloads (1-5, default: 1)
- `--metadata`: Fetch book metadata and covers
- `--listen`: Keep running and download new files as they appear
- `--force`: Re-download files even if they exist
- `--rescan`: Ignore checkpoint and scan entire channel history
- `--verify-hash`: Compute SHA256 hash for integrity verification
- `--channel NAME`: Override the channel from config file

**Examples**:

```bash
# Fast download with metadata
python main.py download --concurrency 5 --metadata

# Force re-download everything
python main.py download --force --rescan

# Download from a different channel
python main.py download --channel @anotherchannel
```

### Metadata Mode

```bash
python main.py metadata [OPTIONS]
```

**Options**:
- `--source-dir DIR`: Directory with PDF/EPUB files (default: `downloads`)
- `--output FILE`: Manifest output file (default: `manifest.json`)
- `--concurrency N`: Concurrent metadata fetches (default: 10)

**Examples**:

```bash
# Process all books in a folder
python main.py metadata --source-dir /path/to/books

# Conservative processing (fewer API calls)
python main.py metadata --concurrency 5
```

### Scan Mode

```bash
python main.py scan [OPTIONS]
```

**Options**:
- `--channel NAME`: Override the channel from config file

## How It Works

### Download Flow

1. **Connects** to Telegram using your credentials
2. **Scans** the channel for PDF/EPUB files
3. **Downloads** files concurrently (respecting the limit)
4. **Saves checkpoint** after each file (safe to interrupt)
5. **Fetches metadata** (if `--metadata` is enabled)
6. **Updates manifest** with file information

### Metadata Enrichment

When enabled, for each book:
1. Extracts the title from filename
2. Queries OpenLibrary API (primary source)
3. Falls back to Google Books API if needed
4. Saves metadata as `{filename}.json`
5. Downloads cover as `{filename}_cover.jpg`

### File Structure

```
downloads/
├── manifest.json              # Checkpoint and file index
├── book1.pdf
├── book1.json                 # Metadata (if --metadata used)
├── book1_cover.jpg            # Cover (if available)
├── book2.epub
├── book2.json
└── book2_cover.jpg
```

## Advanced Features

### Resuming Downloads

The downloader automatically saves progress in `manifest.json`. If interrupted:
- ✅ Just run the same command again
- ✅ Already downloaded files are skipped
- ✅ Downloads resume from the last checkpoint

### Concurrent Operations

**Concurrency limits** (for stability):
- Downloads: Max 5 concurrent (Telegram API limitation)
- Metadata: Max 10 concurrent (API rate limiting)

**Performance example** (100 books):
- Sequential: ~5 minutes
- Concurrent (10): ~30 seconds

### Session Management

First run will ask for your phone number and verification code. The session is saved locally and reused for future runs.

**Session files** (auto-managed):
- `downloader.session`: Download operations
- `scan_session.session`: Scan operations

## Keyboard Shortcuts

- **Ctrl+C**: Graceful shutdown
  - Completes in-flight downloads
  - Saves manifest
  - Clean exit

## Troubleshooting

### "Config file not found"
Create `telegram.conf` with your API credentials (see Configuration section).

### "Session corrupted" or login issues
Delete session files and run again:
```bash
rm *.session
python main.py download
```

### Downloads are slow
Try increasing concurrency:
```bash
python main.py download --concurrency 3
```

### "Rate limit" or API errors
Reduce concurrency or wait a few minutes:
```bash
python main.py download --concurrency 1
```

### Files are corrupted
Use hash verification:
```bash
python main.py download --verify-hash
```

## Performance Tips

**For fast downloads**:
```bash
python main.py download --concurrency 5
```

**For reliability** (unstable connections):
```bash
python main.py download --concurrency 1 --verify-hash
```

**For complete metadata**:
```bash
# Option 1: During download (slower)
python main.py download --metadata --concurrency 3

# Option 2: After download (faster total time)
python main.py download --concurrency 5
python main.py metadata --concurrency 20
```

## Security Notes

- API credentials are stored in `telegram.conf` - keep this file private
- Session files contain authentication data - don't share them
- The tool only downloads, never uploads or modifies channel content
- All operations are read-only from Telegram's perspective

## License

This project is provided as-is for personal use.

## Disclaimer

This tool is provided for educational and personal use only. This tool ahs been developed with the support of generative AI and as such the author does not promise full reliability. The author takes no responsibility for how this software is used or any consequences of its use. Users are solely responsible for:

- Ensuring they have the legal right to download content from any Telegram channel
- Complying with copyright laws in their jurisdiction
- Respecting Telegram's Terms of Service
- Any content downloaded using this tool

The tool itself is a neutral utility for downloading files from Telegram channels you have access to. It does not bypass any security measures or access restrictions. Use it responsibly and ethically.

## Support

For issues or questions:
1. Check the troubleshooting section above
2. Review command examples
3. Ensure your `telegram.conf` is correctly configured
4. Check that you have a stable internet connection
