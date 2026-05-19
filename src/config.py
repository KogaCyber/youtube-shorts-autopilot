import os
import yaml
from pathlib import Path
from dotenv import load_dotenv

_config = None


def load_config(path: str = "config/settings.yaml", force: bool = False) -> dict:
    global _config
    if _config and not force:
        return _config

    load_dotenv()

    with open(path) as f:
        _config = yaml.safe_load(f)

    # Env overrides
    if key := os.environ.get("ANTHROPIC_API_KEY"):
        _config["ai"]["api_key"] = key
    if key := os.environ.get("PEXELS_API_KEY"):
        _config["pexels"]["api_key"] = key

    return _config


def get_config() -> dict:
    if _config is None:
        return load_config()
    return _config
