"""Stylish Unicode typography, safe Telegram HTML converter, and v4 /start card."""

import html
import re
from typing import Dict, List

from emojis import upgrade_html_with_premium_emojis

_SMALL_CAPS_MAP = str.maketrans({
    "a": "ᴀ", "b": "ʙ", "c": "ᴄ", "d": "ᴅ", "e": "ᴇ", "f": "ꜰ", "g": "ɢ",
    "h": "ʜ", "i": "ɪ", "j": "ᴊ", "k": "ᴋ", "l": "ʟ", "m": "ᴍ", "n": "ɴ",
    "o": "ᴏ", "p": "ᴘ", "q": "ǫ", "r": "ʀ", "s": "ꜱ", "t": "ᴛ", "u": "ᴜ",
    "v": "ᴠ", "w": "ᴡ", "x": "x", "y": "ʏ", "z": "ᴢ",
})

_FENCE_RE = re.compile(r"```(?:[a-zA-Z0-9_+-]+)?\n?(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
_ITALIC_RE = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")


def small_caps(text: str) -> str:
    return (text or "").lower().translate(_SMALL_CAPS_MAP)


def chunk_plain_text(text: str, max_len: int = 3400) -> List[str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_len:
        return [cleaned]
    chunks: List[str] = []
    remaining = cleaned
    while remaining:
        if len(remaining) <= max_len:
            chunks.append(remaining.strip())
            break
        split_at = remaining.rfind("\n\n", 0, max_len)
        if split_at == -1:
            split_at = remaining.rfind("\n", 0, max_len)
        if split_at == -1:
            split_at = remaining.rfind(" ", 0, max_len)
        if split_at == -1 or split_at < max_len // 3:
            split_at = max_len
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    return [c for c in chunks if c]


def markdown_to_safe_telegram_html(
    text: str,
    emoji_map: Dict[str, str] = None,
    use_premium_emojis: bool = True,
) -> str:
    src = (text or "").strip()
    if not src:
        return ""
    tokens = {}

    def _stash(fragment: str) -> str:
        key = f"\x00T{len(tokens)}\x00"
        tokens[key] = fragment
        return key

    def _replace_fence(match: re.Match) -> str:
        return _stash(f"<pre><code>{html.escape(match.group(1).strip(chr(10)))}</code></pre>")

    def _replace_inline_code(match: re.Match) -> str:
        return _stash(f"<code>{html.escape(match.group(1))}</code>")

    work = _FENCE_RE.sub(_replace_fence, src)
    work = _INLINE_CODE_RE.sub(_replace_inline_code, work)
    work = html.escape(work)
    work = _BOLD_RE.sub(r"<b>\1</b>", work)
    work = _ITALIC_RE.sub(r"<i>\1</i>", work)
    for key, fragment in tokens.items():
        work = work.replace(key, fragment)
    if emoji_map and use_premium_emojis:
        work = upgrade_html_with_premium_emojis(work, emoji_map, enabled=True)
    return work


def strip_basic_markdown(text: str) -> str:
    out = re.sub(r"\*\*(.+?)\*\*", r"\1", text or "", flags=re.DOTALL)
    out = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", out)
    return out.strip()


def format_welcome_card(
    bot_name: str,
    first_name: str,
    mood_label: str,
    providers: List[str] = None,
    emoji_map: Dict[str, str] = None,
    use_premium_emojis: bool = True,
) -> str:
    safe_name = html.escape(first_name or "Jaan")
    safe_bot = html.escape(bot_name)
    ai_line = ", ".join(p.upper() for p in (providers or [])) or "Setup pending"
    card = (
        f"✨ <b>{safe_bot}</b> ✨\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<blockquote>अरे <b>{safe_name}</b>! कहाँ गायब थे इतने टाइम से? 😉\n"
        f"मज़ा, मस्ती, फ़ोटो/वॉयस चैट, ग्रुप मेमोरी और मिनी गेम्स — सब कुछ तैयार है 💕</blockquote>\n"
        f"• <b>{small_caps('Mood')}:</b> <code>{html.escape(mood_label)}</code> | <b>{small_caps('AI')}:</b> <code>{html.escape(ai_line)}</code>\n"
        f"• <b>{small_caps('Chat')}:</b> सीधा टेक्स्ट, फोटो या वॉयस नोट भेजो (नॉर्मल चैट पर कोई बटन नहीं)\n"
        f"• <b>{small_caps('Games')}:</b> <code>/roast</code> • <code>/ship</code> • <code>/truth</code> • <code>/dare</code> • <code>/top</code>\n"
        f"• <b>{small_caps('Memory')}:</b> <code>/members</code> • <code>/member</code> • <code>/note</code> • <code>/setbday</code>"
    )
    if emoji_map and use_premium_emojis:
        card = upgrade_html_with_premium_emojis(card, emoji_map, enabled=True)
    return card
