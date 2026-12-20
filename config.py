"""Central configuration for MGB Fast GF Chatbot v4 (Multi-AI Edition).

Every environment variable, default, and branding link is defined once here
so there are zero duplicate keys or missing imports across modules.
"""

import os
from typing import Dict, List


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


def _parse_float(value: str, default: float = 0.0) -> float:
    try:
        cleaned = (value or "").strip()
        return float(cleaned) if cleaned else default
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


def _parse_csv(raw: str) -> List[str]:
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _parse_pair_map(raw: str, require_digit_val: bool = False) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not raw:
        return result
    for pair in raw.split(","):
        if "=" not in pair:
            continue
        key, val = pair.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key or not val:
            continue
        if require_digit_val and not (val.isdigit() and 10 <= len(val) <= 25):
            continue
        result[key] = val
    return result


# --- Required Core Variables ---
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID: int = _parse_int(os.getenv("OWNER_ID", "0"), 0)

# --- Multi-AI API Keys (single key OR comma-separated backup keys!) ---
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "").strip()
GEMINI_THINKING_BUDGET = _parse_optional_int(os.getenv("GEMINI_THINKING_BUDGET", ""))

OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "").strip()
OPENAI_BASE_URL: str = (os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1").rstrip("/")
OPENAI_TRANSCRIBE_MODEL: str = os.getenv("OPENAI_TRANSCRIBE_MODEL", "").strip() or "whisper-1"

GROK_API_KEY: str = os.getenv("GROK_API_KEY", "").strip()
GROK_MODEL: str = os.getenv("GROK_MODEL", "").strip()
GROK_BASE_URL: str = (os.getenv("GROK_BASE_URL", "").strip() or "https://api.x.ai/v1").rstrip("/")

AI_PROVIDER_ORDER: List[str] = [
    p.lower() for p in _parse_csv(os.getenv("AI_PROVIDER_ORDER", "gemini,openai,grok"))
    if p.lower() in {"gemini", "openai", "grok"}
] or ["gemini", "openai", "grok"]
AI_ROUTING_MODE: str = (os.getenv("AI_ROUTING_MODE", "fallback").strip().lower() or "fallback")
if AI_ROUTING_MODE not in {"fallback", "round_robin"}:
    AI_ROUTING_MODE = "fallback"
AI_TIMEOUT_SEC: float = max(8.0, min(60.0, _parse_float(os.getenv("AI_TIMEOUT_SEC", "22"), 22.0)))
AI_RATE_COOLDOWN_SEC: int = max(15, min(3600, _parse_int(os.getenv("AI_RATE_COOLDOWN_SEC", "60"), 60)))
AI_QUOTA_COOLDOWN_SEC: int = max(300, min(86400 * 7, _parse_int(os.getenv("AI_QUOTA_COOLDOWN_SEC", "21600"), 21600)))
MAX_OUTPUT_TOKENS: int = max(128, min(2048, _parse_int(os.getenv("MAX_OUTPUT_TOKENS", "500"), 500)))

# --- Database, Hosting & Logging ---
MONGO_URI: str = os.getenv("MONGO_URI", "").strip()
PUBLIC_MODE_DEFAULT: bool = _parse_bool(os.getenv("PUBLIC_MODE", "false"), False)
PUBLIC_URL: str = os.getenv("PUBLIC_URL", "").strip().rstrip("/")
LOGGER_ID: int = _parse_int(os.getenv("LOGGER_ID", "0"), 0)

# --- UI, Memory & Premium Emoji ---
BOT_NAME: str = os.getenv("BOT_NAME", "").strip() or "╰┈ᴹᴳᴮ┈➤ ɢꜰ ᴄʜᴀᴛʙᴏᴛ"
MAX_HISTORY: int = max(4, min(40, _parse_int(os.getenv("MAX_HISTORY", "12"), 12)))
USE_BUTTON_STYLES: bool = _parse_bool(os.getenv("USE_BUTTON_STYLES", "true"), True)
USE_PREMIUM_EMOJIS: bool = _parse_bool(os.getenv("USE_PREMIUM_EMOJIS", "true"), True)
PREMIUM_EMOJI_MAP: Dict[str, str] = _parse_pair_map(os.getenv("PREMIUM_EMOJI_MAP", ""), require_digit_val=True)
STICKER_MAP: Dict[str, str] = _parse_pair_map(os.getenv("STICKER_MAP", ""), require_digit_val=False)

# --- Group Memory, Facts, Reactions & Games ---
MAX_GROUP_LOG: int = max(10, min(80, _parse_int(os.getenv("MAX_GROUP_LOG", "24"), 24)))
MAX_GROUP_MEMBER_MSGS: int = max(3, min(20, _parse_int(os.getenv("MAX_GROUP_MEMBER_MSGS", "8"), 8)))
MAX_GROUP_MEMBERS_IN_CONTEXT: int = max(10, min(100, _parse_int(os.getenv("MAX_GROUP_MEMBERS_IN_CONTEXT", "45"), 45)))
GROUP_AUTO_REPLY_DEFAULT: bool = _parse_bool(os.getenv("GROUP_AUTO_REPLY", "true"), True)
AUTO_SYNC_ADMINS: bool = _parse_bool(os.getenv("AUTO_SYNC_ADMINS", "true"), True)
ENABLE_AUTO_FACT_LEARNING: bool = _parse_bool(os.getenv("ENABLE_AUTO_FACT_LEARNING", "true"), True)
ENABLE_AUTO_REACTIONS: bool = _parse_bool(os.getenv("ENABLE_AUTO_REACTIONS", "true"), True)
ENABLE_STICKER_REPLIES: bool = _parse_bool(os.getenv("ENABLE_STICKER_REPLIES", "true"), True)

# --- Multimodal (Vision + Voice STT/TTS) ---
ENABLE_VISION: bool = _parse_bool(os.getenv("ENABLE_VISION", "true"), True)
ENABLE_VOICE_STT: bool = _parse_bool(os.getenv("ENABLE_VOICE_STT", "true"), True)
ENABLE_VOICE_TTS: bool = _parse_bool(os.getenv("ENABLE_VOICE_TTS", "true"), True)
TTS_VOICE: str = os.getenv("TTS_VOICE", "").strip() or "hi-IN-SwaraNeural"
MAX_MEDIA_BYTES: int = max(1_000_000, min(20_000_000, _parse_int(os.getenv("MAX_MEDIA_BYTES", "8388608"), 8388608)))

# --- Rate Limit & Flood Guard ---
USER_COOLDOWN_SEC: float = max(0.0, min(30.0, _parse_float(os.getenv("USER_COOLDOWN_SEC", "2.0"), 2.0)))
USER_MAX_PER_MIN: int = max(2, min(120, _parse_int(os.getenv("USER_MAX_PER_MIN", "12"), 12)))
GROUP_MAX_PER_MIN: int = max(4, min(200, _parse_int(os.getenv("GROUP_MAX_PER_MIN", "24"), 24)))

# --- Scheduler (Birthdays, Idle Check-in & Auto Backup) ---
TIMEZONE_OFFSET_MIN: int = _parse_int(os.getenv("TIMEZONE_OFFSET_MIN", "330"), 330)  # IST +05:30
ENABLE_BIRTHDAY_WISHES: bool = _parse_bool(os.getenv("ENABLE_BIRTHDAY_WISHES", "true"), True)
ENABLE_IDLE_CHECKIN: bool = _parse_bool(os.getenv("ENABLE_IDLE_CHECKIN", "false"), False)
IDLE_CHECKIN_HOURS: int = max(2, min(168, _parse_int(os.getenv("IDLE_CHECKIN_HOURS", "12"), 12)))
ENABLE_AUTO_BACKUP: bool = _parse_bool(os.getenv("ENABLE_AUTO_BACKUP", "true"), True)
BACKUP_INTERVAL_HOURS: int = max(1, min(168, _parse_int(os.getenv("BACKUP_INTERVAL_HOURS", "24"), 24)))

# --- Single-Source Branding & Links ---
OWNER_HANDLE: str = "@MGB_NOT_FREE_1"
OWNER_URL: str = "https://t.me/MGB_NOT_FREE_1"
CHANNEL_URL: str = "https://t.me/mgb_coder_96"
GROUP_URL: str = "https://t.me/DEVIL_HOUSE_WELLCOM"

# --- Runtime Constants ---
TG_API_BASE: str = f"https://api.telegram.org/bot{BOT_TOKEN}" if BOT_TOKEN else ""
GEMINI_API_BASE: str = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_PROCESSED_UPDATES: int = 1000
AI_AUTH_COOLDOWN_SEC: int = 86400
REACTION_PROBABILITY: float = 0.35

# Helper accessors for comma-separated multi-key pools
GEMINI_API_KEYS: List[str] = _parse_csv(GEMINI_API_KEY)
OPENAI_API_KEYS: List[str] = _parse_csv(OPENAI_API_KEY)
GROK_API_KEYS: List[str] = _parse_csv(GROK_API_KEY)
