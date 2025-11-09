import configparser
from pathlib import Path

def load_config(config_path: str | Path = "telegram.conf") -> dict:
    """
    Loads Telegram API configuration from an .ini file.
    Expects a [DEFAULT] section with API_ID, API_HASH, and CHANNEL_NAME.
    """
    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    parser = configparser.ConfigParser()
    parser.read(config_path, encoding="utf-8")

    try:
        cfg = parser["DEFAULT"]
        return {
            "api_id": int(cfg["API_ID"]),
            "api_hash": cfg["API_HASH"].strip(),
            "channel_name": cfg["CHANNEL_NAME"].strip(),
        }
    except KeyError as e:
        raise KeyError(f"Missing required config key: {e}") from e
