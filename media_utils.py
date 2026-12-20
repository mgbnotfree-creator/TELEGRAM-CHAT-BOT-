"""Multimodal helpers: Telegram file download, Hindi/English TTS, and emoji reactions."""

import io
import logging
import random
import re
from typing import Optional, Tuple

import httpx

import config

log = logging.getLogger("mgb_gf_bot.media")

try:
    import edge_tts
except ImportError:  # pragma: no cover
    edge_tts = None

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_MD_CLEAN_RE = re.compile(r"[`*_~>|#]")
_EMOJI_STRIP_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]+",
    flags=re.UNICODE,
)

# Zero-API-cost auto reaction patterns using Telegram's widely supported reaction emojis.
_REACTION_RULES = (
    (re.compile(r"(haha|hehe|lol|lmao|rofl|😂|🤣|मज़ाक|हंसी|फनी|कॉमेडी|जोक)", re.I), ["😂", "🤣"]),
    (re.compile(r"(love|pyar|pyaar|jaan|janu|miss\s+you|❤️|💕|😍|😘|प्यार|लव|क्यूट|cute)", re.I), ["❤️", "😍", "🔥"]),
    (re.compile(r"(birthday|bday|happy\s+b|congrats|congratulations|party|🎉|🎂|बधाई|जन्मदिन)", re.I), ["🎉", "🔥", "👏"]),
    (re.compile(r"(wow|op|legend|awesome|mast|kadak|bawal|🔥|⚡|🤩|धांसू|जबरदस्त)", re.I), ["🔥", "👏", "🤩"]),
    (re.compile(r"(sad|dukh|cry|rona|🥺|😢|😭|थक|बोर|अकेला|miss)", re.I), ["🥺", "❤️"]),
    (re.compile(r"(thanks|thank\s+you|shukriya|dhanyavad|🙏|👍)", re.I), ["👍", "❤️"]),
)


def pick_best_photo(msg: dict) -> Optional[Tuple[str, int]]:
    """Choose a clear medium/large photo <= ~1280px wide to stay fast & cheap on vision."""
    photos = msg.get("photo") or []
    if not photos:
        return None
    suitable = [p for p in photos if int(p.get("width", 0)) <= 1300]
    chosen = suitable[-1] if suitable else photos[-1]
    fid = chosen.get("file_id")
    size = int(chosen.get("file_size") or 0)
    return (fid, size) if fid else None


async def download_tg_file_bytes(
    client: httpx.AsyncClient,
    file_id: str,
    max_bytes: int = 0,
) -> Optional[Tuple[bytes, str]]:
    """Fetch a Telegram file safely with a strict max-byte guard."""
    limit = max_bytes or config.MAX_MEDIA_BYTES
    if not config.BOT_TOKEN or not file_id:
        return None
    try:
        meta_resp = await client.post(
            f"{config.TG_API_BASE}/getFile",
            json={"file_id": file_id},
            timeout=15.0,
        )
        meta = meta_resp.json()
        if not meta.get("ok"):
            log.warning("getFile failed: %s", meta.get("description"))
            return None
        res = meta.get("result") or {}
        fsize = int(res.get("file_size") or 0)
        fpath = res.get("file_path") or ""
        if not fpath or (fsize and fsize > limit):
            log.warning("Skipping file download (path=%s size=%d limit=%d)", fpath, fsize, limit)
            return None

        dl_url = f"https://api.telegram.org/file/bot{config.BOT_TOKEN}/{fpath}"
        file_resp = await client.get(dl_url, timeout=25.0)
        if file_resp.status_code != 200 or not file_resp.content:
            return None
        if len(file_resp.content) > limit:
            return None

        ext = fpath.rsplit(".", 1)[-1].lower() if "." in fpath else ""
        mime_map = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "png": "image/png",
            "webp": "image/webp",
            "ogg": "audio/ogg",
            "oga": "audio/ogg",
            "mp3": "audio/mpeg",
            "m4a": "audio/mp4",
            "wav": "audio/wav",
        }
        mime = mime_map.get(ext, "application/octet-stream")
        return file_resp.content, mime
    except Exception as exc:
        log.warning("Telegram file download error: %s", exc)
        return None


def clean_text_for_tts(text: str, max_chars: int = 380) -> str:
    """Strip markdown, links, code blocks & emojis so voice replies sound natural."""
    out = re.sub(r"```.*?```", "", text or "", flags=re.DOTALL)
    out = _URL_RE.sub("", out)
    out = re.sub(r"<[^>]+>", "", out)
    out = _MD_CLEAN_RE.sub(" ", out)
    out = _EMOJI_STRIP_RE.sub("", out)
    out = re.sub(r"\s+", " ", out).strip()
    if len(out) > max_chars:
        cut = out.rfind(" ", 0, max_chars)
        out = out[:cut if cut > 120 else max_chars].strip()
    return out


async def synthesize_tts_mp3(text: str, voice: Optional[str] = None) -> Optional[bytes]:
    """Generate Hindi/English MP3 audio via edge-tts without requiring ffmpeg."""
    if not config.ENABLE_VOICE_TTS or edge_tts is None:
        return None
    spoken = clean_text_for_tts(text)
    if len(spoken) < 2:
        return None
    chosen_voice = voice or config.TTS_VOICE
    try:
        comm = edge_tts.Communicate(spoken, chosen_voice)
        buf = io.BytesIO()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                buf.write(chunk["data"])
        audio_bytes = buf.getvalue()
        return audio_bytes if audio_bytes else None
    except Exception as exc:
        log.warning("edge-tts synthesis failed: %s", exc)
        return None


def detect_reaction_emoji(text: str, probability: float = 0.35) -> Optional[str]:
    """Zero-token emoji reaction selector for playful group messages."""
    src = (text or "").strip()
    if len(src) < 3:
        return None
    for pattern, emojis in _REACTION_RULES:
        if pattern.search(src):
            if random.random() <= probability:
                return random.choice(emojis)
            return None
    return None
