"""Central configuration for MGB Fast GF Chatbot v3.

All environment variables, links, and runtime defaults live here once
so there are zero duplicate keys or missing imports across modules.
"""

import os
from typing import Dict


def _parse_bool(value: str, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str, default: int = 0) -> int:
    try:
        cleaned = (value or "").strip()
        return int(cleaned) if cleaned else default
    except ValueError:
        return default


def _parse_optional_int(value: str):
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def _parse_emoji_map(raw: str) -> Dict[str, str]:
    """Parse '😘=1234567890123,💕=9876543210987' into a validated dict."""
    result: Dict[str, str] = {}
    if not raw:
        return result
    for pair in raw.split(","):
        if "=" not in pair:
            continue
        emoji, eid = pair.split("=", 1)
        emoji = emoji.strip()
        eid = eid.strip()
        if emoji and eid.isdigit() and 10 <= len(eid) <= 25:
            result[emoji] = eid
    return result


# --- Required Render Environment Variables ---
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "").strip()
OWNER_ID: int = _parse_int(os.getenv("OWNER_ID", "0"), 0)

# --- Optional Database & Access ---
MONGO_URI: str = os.getenv("MONGO_URI", "").strip()
PUBLIC_MODE_DEFAULT: bool = _parse_bool(os.getenv("PUBLIC_MODE", "false"), False)
PUBLIC_URL: str = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
LOGGER_ID: int = _parse_int(os.getenv("LOGGER_ID", "0"), 0)

# --- Speed & AI Tuning ---
MAX_HISTORY: int = max(4, min(40, _parse_int(os.getenv("MAX_HISTORY", "12"), 12)))
MAX_OUTPUT_TOKENS: int = max(128, min(2048, _parse_int(os.getenv("MAX_OUTPUT_TOKENS", "500"), 500)))
GEMINI_THINKING_BUDGET = _parse_optional_int(os.getenv("GEMINI_THINKING_BUDGET", ""))
AI_TIMEOUT_SEC: float = max(8.0, min(60.0, float(os.getenv("AI_TIMEOUT_SEC", "22") or "22")))

# --- Group Member Memory & Funny Q&A ---
MAX_GROUP_LOG: int = max(10, min(80, _parse_int(os.getenv("MAX_GROUP_LOG", "24"), 24)))
MAX_GROUP_MEMBER_MSGS: int = max(3, min(20, _parse_int(os.getenv("MAX_GROUP_MEMBER_MSGS", "8"), 8)))
MAX_GROUP_MEMBERS_IN_CONTEXT: int = max(10, min(100, _parse_int(os.getenv("MAX_GROUP_MEMBERS_IN_CONTEXT", "45"), 45)))
GROUP_AUTO_REPLY_DEFAULT: bool = _parse_bool(os.getenv("GROUP_AUTO_REPLY", "true"), True)
AUTO_SYNC_ADMINS: bool = _parse_bool(os.getenv("AUTO_SYNC_ADMINS", "true"), True)

# --- UI, Branding & Premium Emoji ---
USE_BUTTON_STYLES: bool = _parse_bool(os.getenv("USE_BUTTON_STYLES", "true"), True)
USE_PREMIUM_EMOJIS: bool = _parse_bool(os.getenv("USE_PREMIUM_EMOJIS", "true"), True)
PREMIUM_EMOJI_MAP: Dict[str, str] = _parse_emoji_map(os.getenv("PREMIUM_EMOJI_MAP", ""))
BOT_NAME: str = os.getenv("BOT_NAME", "").strip() or "╰┈ᴹᴳᴮ┈➤ ɢꜰ ᴄʜᴀᴛʙᴏᴛ"

# --- Single-Source Branding & Links ---
OWNER_HANDLE: str = "@MGB_NOT_FREE_1"
OWNER_URL: str = "https://t.me/MGB_NOT_FREE_1"
CHANNEL_URL: str = "https://t.me/mgb_coder_96"
GROUP_URL: str = "https://t.me/DEVIL_HOUSE_WELLCOM"

# --- Runtime Constants ---
TG_API_BASE: str = f"https://api.telegram.org/bot{BOT_TOKEN}" if BOT_TOKEN else ""
GEMINI_API_BASE: str = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_PROCESSED_UPDATES: int = 1000
