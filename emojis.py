"""Telegram Premium Custom Emoji helpers (<tg-emoji emoji-id="...">emoji</tg-emoji>).

Zero fake IDs are shipped. Real IDs can be set via:
  1. Owner command in Telegram: reply to a Premium Emoji message with /setemoji
  2. Environment variable: PREMIUM_EMOJI_MAP="😘=1234567890123,😂=9876543210987"
"""

import html
import re
from typing import Dict, List, Tuple

_TG_EMOJI_TAG_RE = re.compile(r'<tg-emoji\s+emoji-id="[^"]+">(.*?)</tg-emoji>', re.DOTALL)
_PROTECTED_HTML_RE = re.compile(
    r"(<pre>.*?</pre>|<code>.*?</code>|<tg-emoji\b[^>]*>.*?</tg-emoji>|<[^>]+>)",
    re.DOTALL | re.IGNORECASE,
)


def is_valid_emoji_id(emoji_id: str) -> bool:
    """Validate Telegram numeric custom_emoji_id format."""
    cleaned = (emoji_id or "").strip()
    return cleaned.isdigit() and 10 <= len(cleaned) <= 25


def utf16_slice(text: str, offset: int, length: int) -> str:
    """Slice Python text using Telegram Bot API UTF-16 code-unit offsets."""
    if not text or offset < 0 or length <= 0:
        return ""
    encoded = text.encode("utf-16-le")
    start_b = offset * 2
    end_b = (offset + length) * 2
    if start_b >= len(encoded):
        return ""
    return encoded[start_b:end_b].decode("utf-16-le", errors="ignore")


def extract_custom_emojis(message: dict) -> List[Tuple[str, str]]:
    """Extract (fallback_emoji, custom_emoji_id) pairs from text/caption entities."""
    found: List[Tuple[str, str]] = []
    seen = set()
    for text_key, ent_key in (("text", "entities"), ("caption", "caption_entities")):
        raw_text = message.get(text_key) or ""
        entities = message.get(ent_key) or []
        for ent in entities:
            if ent.get("type") != "custom_emoji":
                continue
            eid = str(ent.get("custom_emoji_id") or "").strip()
            if not is_valid_emoji_id(eid):
                continue
            fallback = utf16_slice(raw_text, int(ent.get("offset", 0)), int(ent.get("length", 0))).strip()
            if not fallback:
                fallback = "✨"
            key = (fallback, eid)
            if key not in seen:
                seen.add(key)
                found.append(key)
    return found


def render_emoji(fallback: str, emoji_map: Dict[str, str], enabled: bool = True) -> str:
    """Return <tg-emoji> HTML tag if configured, else plain fallback Unicode emoji."""
    eid = (emoji_map or {}).get(fallback)
    if enabled and eid and is_valid_emoji_id(eid):
        return f'<tg-emoji emoji-id="{eid}">{html.escape(fallback)}</tg-emoji>'
    return html.escape(fallback)


def upgrade_html_with_premium_emojis(
    html_text: str,
    emoji_map: Dict[str, str],
    enabled: bool = True,
) -> str:
    """Upgrade matching emojis in plain HTML text segments only.

    Skips HTML tags, attributes, existing <tg-emoji>, <code>, and <pre> blocks.
    """
    if not enabled or not html_text or not emoji_map:
        return html_text

    valid_keys = sorted(
        (k for k, v in emoji_map.items() if k and is_valid_emoji_id(v)),
        key=len,
        reverse=True,
    )
    if not valid_keys:
        return html_text

    pattern = re.compile("|".join(re.escape(k) for k in valid_keys))

    def _replace_match(m: re.Match) -> str:
        em = m.group(0)
        eid = emoji_map[em]
        return f'<tg-emoji emoji-id="{eid}">{em}</tg-emoji>'

    parts = _PROTECTED_HTML_RE.split(html_text)
    out: List[str] = []
    for idx, chunk in enumerate(parts):
        # Even indices are raw text outside protected tags/blocks.
        if idx % 2 == 0 and chunk:
            out.append(pattern.sub(_replace_match, chunk))
        else:
            out.append(chunk)
    return "".join(out)


def strip_tg_emoji_tags(text: str) -> str:
    """Strip <tg-emoji> wrappers back to plain fallback emojis for safe retries."""
    return _TG_EMOJI_TAG_RE.sub(r"\1", text or "")
