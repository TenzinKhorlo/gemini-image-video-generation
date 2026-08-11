"""Shared plumbing for the image and video harnesses: auth, history, helpers."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent


class GeminiError(RuntimeError):
    """Anything that went wrong that the caller can act on."""


# --------------------------------------------------------------------------- #
# auth
# --------------------------------------------------------------------------- #

KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")

# Checked in order; the first hit wins.
KEY_FILES = (
    Path.cwd() / ".env",
    ROOT / ".env",
    Path.home() / ".gemini" / "api_key",
    Path.home() / ".config" / "gemini" / "api_key",
)


def _key_from_file(path: Path) -> str | None:
    """Accepts a KEY=value .env line or a file holding just the key."""
    try:
        text = path.read_text()
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            return line.strip("'\"")  # bare key file
        key, _, value = line.partition("=")
        if key.strip() in KEY_VARS and value.strip():
            return value.strip().strip("'\"")
    return None


def api_key() -> str:
    for var in KEY_VARS:
        if os.environ.get(var):
            return os.environ[var]
    for path in KEY_FILES:
        if path.is_file():
            value = _key_from_file(path)
            if value:
                os.environ.setdefault("GEMINI_API_KEY", value)
                return value
    raise GeminiError(
        "No API key found. Set GEMINI_API_KEY in your environment, or save it to "
        "~/.gemini/api_key, or add GEMINI_API_KEY=... to a .env file here. "
        "Get one at https://aistudio.google.com/apikey"
    )


# --------------------------------------------------------------------------- #
# output location
# --------------------------------------------------------------------------- #

def output_dir(override: str | Path | None = None) -> Path:
    """Where generated media lands: -d flag, else $GEMINI_MEDIA_OUT, else ./outputs."""
    if override:
        return Path(override).expanduser()
    env = os.environ.get("GEMINI_MEDIA_OUT")
    return Path(env).expanduser() if env else Path.cwd() / "outputs"


def get_client() -> Any:
    from google import genai  # imported lazily so --help works without deps

    return genai.Client(api_key=api_key())


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def attr(obj: Any, name: str, default: Any = None) -> Any:
    """Response objects are pydantic models; be tolerant of plain dicts too."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def slugify(text: str, limit: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:limit].rstrip("-") or "output"


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def read_image_file(path: str | Path) -> tuple[bytes, str]:
    import mimetypes

    p = Path(path).expanduser()
    if not p.is_file():
        raise GeminiError(f"Input image not found: {p}")
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise GeminiError(f"Not an image file: {p} (detected {mime})")
    return p.read_bytes(), mime


# --------------------------------------------------------------------------- #
# history
# --------------------------------------------------------------------------- #

class History:
    """Append-only JSON log of generations, so runs can be chained and reviewed."""

    def __init__(self, path: Path, keep: int = 200) -> None:
        self.path = path
        self.keep = keep

    def load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text())
        except json.JSONDecodeError:
            return []
        return data if isinstance(data, list) else []

    def record(self, entry: dict[str, Any]) -> None:
        entries = self.load()
        entries.append({"at": datetime.now().isoformat(timespec="seconds"), **entry})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(entries[-self.keep:], indent=2))

    def tail(self, limit: int = 10) -> list[dict[str, Any]]:
        return self.load()[-limit:]

    def last(self, key: str) -> Any:
        """Most recent non-empty value of `key` across the log."""
        for entry in reversed(self.load()):
            if entry.get(key):
                return entry[key]
        return None
