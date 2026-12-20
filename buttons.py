"""Inline keyboard builder — HTML URL & Hub buttons are ONLY attached on /start."""

from typing import Dict, List, Optional

import config
from styles import small_caps

MOOD_LABELS: Dict[str, str] = {
    "masti": f"😜 {small_caps('Masti')}",
    "sweet": f"💕 {small_caps('Sweet')}",
    "flirty": f"😘 {small_caps('Flirty')}",
    "shayari": f"🌙 {small_caps('Shayari')}",
}

# 4-slot color cycle: blue, green, red, and default/dark (omits 'style' key).
STYLE_CYCLE = ("primary", "success", "danger", None)


def _apply_style(btn: dict, style: Optional[str]) -> dict:
    if config.USE_BUTTON_STYLES and style in ("primary", "success", "danger"):
        btn["style"] = style
    return btn


def url_button(text: str, url: str, style: Optional[str] = None) -> dict:
    return _apply_style({"text": text, "url": url}, style)


def callback_button(text: str, callback_data: str, style: Optional[str] = None) -> dict:
    return _apply_style({"text": text, "callback_data": callback_data}, style)


def webapp_button(text: str, url: str, style: Optional[str] = None) -> dict:
    return _apply_style({"text": text, "web_app": {"url": url}}, style)


def strip_button_styles(reply_markup: Optional[dict]) -> Optional[dict]:
    """Return a clean copy without 'style' keys (automatic Telegram fallback)."""
    if not reply_markup or "inline_keyboard" not in reply_markup:
        return reply_markup
    rows: List[List[dict]] = []
    for row in reply_markup["inline_keyboard"]:
        rows.append([{k: v for k, v in b.items() if k != "style"} for b in row])
    return {"inline_keyboard": rows}


def mood_rows(current_mood: str = "masti", scope: str = "start") -> List[List[dict]]:
    """Build 2x2 mood selector callback rows.

    scope='start' preserves the full /start HTML URL keyboard on mood tap.
    scope='mood' updates only the mood-only keyboard without adding URL buttons.
    """
    btns = []
    for idx, (key, label) in enumerate(MOOD_LABELS.items()):
        prefix = "✅ " if current_mood == key else ""
        btns.append(
            callback_button(
                f"{prefix}{label}",
                f"mood:{scope}:{key}",
                STYLE_CYCLE[idx % len(STYLE_CYCLE)],
            )
        )
    return [btns[:2], btns[2:]]


def start_keyboard(current_mood: str = "masti") -> dict:
    """ONLY used on /start: Mood buttons + HTML Hub WebApp + unique URL buttons."""
    rows = mood_rows(current_mood, scope="start")

    if config.PUBLIC_URL.startswith("https://"):
        rows.append([
            webapp_button(f"🌐 {small_caps('HTML Hub')}", f"{config.PUBLIC_URL}/hub", STYLE_CYCLE[0])
        ])

    rows.append([
        url_button(f"👑 {small_caps('Owner')}", config.OWNER_URL, STYLE_CYCLE[2]),
        url_button(f"📢 {small_caps('Updates')}", config.CHANNEL_URL, STYLE_CYCLE[0]),
    ])
    rows.append([
        url_button(f"💬 {small_caps('Support Group')}", config.GROUP_URL, STYLE_CYCLE[1]),
    ])
    return {"inline_keyboard": rows}


def mood_only_keyboard(current_mood: str = "masti") -> dict:
    """Used ONLY on /mood: pure mood toggle buttons (ZERO URL or HTML Hub buttons)."""
    return {"inline_keyboard": mood_rows(current_mood, scope="mood")}


def owner_request_keyboard() -> dict:
    """Minimal private-mode access button (Owner link only)."""
    return {
        "inline_keyboard": [
            [url_button(f"👑 {small_caps('Request Access')}", config.OWNER_URL, "danger")]
        ]
    }
