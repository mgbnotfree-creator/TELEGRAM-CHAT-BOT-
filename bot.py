"""MGB GF Chatbot v4 (Multi-AI Edition) — FastAPI + Telegram Bot.

Features:
  - Multi-AI Router: Gemini + OpenAI (ChatGPT) + Grok (xAI) with automatic
    quota/rate-limit cooldown & failover (plus comma-separated multi-key pools)
  - Multimodal: Photo Vision, Voice Note STT + edge-tts Audio Replies,
    Mood Sticker Replies, Zero-Cost Auto Emoji Reactions
  - Group Memory: Hindi<->English phonetic matching, live getChatMember checks,
    Auto-Fact Learning (zero-cost regex + selective AI), Birthdays & Streaks
  - Mini-Games: /roast, /ship, /truth, /dare, /top, /bond
  - Interactive 3D /hub Control Dashboard (HMAC-SHA256 initData owner auth)
  - Flood Guard / Rate Limiter, Auto JSON Backup to LOGGER_ID
  - Strictly preserves /start-ONLY HTML URL buttons & Premium Emoji support
"""

import asyncio
import hashlib
import hmac
import html
import json
import logging
import random
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Dict, Optional, Set
from urllib.parse import parse_qsl

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

import config
from ai_client import VALID_MOODS, ai_router
from buttons import (
    MOOD_LABELS,
    mood_only_keyboard,
    owner_request_keyboard,
    start_keyboard,
    strip_button_styles,
)
from database import store
from emojis import (
    extract_custom_emojis,
    is_valid_emoji_id,
    strip_tg_emoji_tags,
    upgrade_html_with_premium_emojis,
)
from games import (
    compute_ship_score,
    fallback_ship_line,
    format_leaderboard,
    progress_bar,
    random_dare,
    random_truth,
)
from group_memory import (
    build_group_context_block,
    compute_fun_title,
    extract_quick_regex_fact,
    find_mentioned_members,
    is_active_status,
    is_member_presence_question,
    looks_fact_worthy,
    now_tz,
    parse_birthday,
    should_auto_reply_in_group,
    status_label,
)
from media_utils import (
    detect_reaction_emoji,
    download_tg_file_bytes,
    pick_best_photo,
    synthesize_tts_mp3,
)
from rate_limit import FloodGuard
from scheduler import run_scheduler_loop, send_json_backup
from styles import (
    chunk_plain_text,
    format_welcome_card,
    markdown_to_safe_telegram_html,
    small_caps,
    strip_basic_markdown,
)
from web_hub import render_hub_html

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("mgb_gf_bot")

BOT_ID: int = 0
BOT_USERNAME: str = ""

_seen_update_queue: deque = deque()
_seen_update_set: Set[int] = set()
_chat_locks: Dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
_active_tasks: Set[asyncio.Task] = set()
_api_client_ref: Optional[httpx.AsyncClient] = None

flood_guard = FloodGuard(
    user_cooldown_sec=config.USER_COOLDOWN_SEC,
    user_max_per_min=config.USER_MAX_PER_MIN,
    group_max_per_min=config.GROUP_MAX_PER_MIN,
)


def _mark_update_seen(update_id: int) -> bool:
    if update_id in _seen_update_set:
        return False
    _seen_update_set.add(update_id)
    _seen_update_queue.append(update_id)
    while len(_seen_update_queue) > config.MAX_PROCESSED_UPDATES:
        old = _seen_update_queue.popleft()
        _seen_update_set.discard(old)
    return True


def is_allowed(user_id: int) -> bool:
    if config.OWNER_ID and user_id == config.OWNER_ID:
        return True
    if store.get_public_mode():
        return True
    return store.is_auth(user_id)


def _track_task(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _active_tasks.add(task)
    task.add_done_callback(_active_tasks.discard)
    return task


def verify_telegram_init_data(init_data: str, bot_token: str, max_age_sec: int = 86400) -> Optional[dict]:
    """Verify Telegram WebApp initData signature using HMAC-SHA256."""
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        return None
    received_hash = parsed.pop("hash", "")
    if not received_hash:
        return None

    auth_date = parsed.get("auth_date", "")
    if not auth_date.isdigit():
        return None
    if abs(time.time() - int(auth_date)) > max_age_sec:
        return None

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc_hash, received_hash):
        return None

    raw_user = parsed.get("user")
    if not raw_user:
        return None
    try:
        return json.loads(raw_user)
    except ValueError:
        return None


def _require_owner_webapp(request: Request) -> dict:
    if not config.OWNER_ID or not config.BOT_TOKEN:
        raise HTTPException(status_code=503, detail="Bot owner config incomplete")
    init_data = request.headers.get("X-Telegram-Init-Data", "").strip()
    user = verify_telegram_init_data(init_data, config.BOT_TOKEN)
    if not user or int(user.get("id", 0)) != config.OWNER_ID:
        raise HTTPException(status_code=403, detail="Owner verification failed")
    return user


async def tg_call(
    client: httpx.AsyncClient,
    method: str,
    payload: dict,
    allow_fallback: bool = True,
) -> dict:
    if not config.TG_API_BASE:
        return {"ok": False, "description": "BOT_TOKEN missing"}
    try:
        resp = await client.post(f"{config.TG_API_BASE}/{method}", json=payload, timeout=20.0)
        data = resp.json()
    except Exception as exc:
        log.warning("Telegram %s failed: %s", method, exc)
        return {"ok": False, "description": str(exc)}

    if data.get("ok") or not allow_fallback:
        if not data.get("ok"):
            log.warning("Telegram %s error: %s", method, data.get("description"))
        return data

    desc = (data.get("description") or "").lower()
    if "style" in desc and "reply_markup" in payload:
        retry = dict(payload)
        retry["reply_markup"] = strip_button_styles(payload["reply_markup"])
        return await tg_call(client, method, retry, allow_fallback=True)

    if (
        ("custom_emoji" in desc or "document_invalid" in desc or "emoji" in desc)
        and ("text" in payload and "<tg-emoji" in payload["text"])
    ):
        retry = dict(payload)
        retry["text"] = strip_tg_emoji_tags(payload["text"])
        return await tg_call(client, method, retry, allow_fallback=False)

    if ("parse entities" in desc or "entity" in desc) and payload.get("parse_mode"):
        retry = dict(payload)
        retry.pop("parse_mode", None)
        if "text" in retry:
            retry["text"] = re.sub(r"<[^>]+>", "", strip_tg_emoji_tags(retry["text"]))
        return await tg_call(client, method, retry, allow_fallback=False)

    log.warning("Telegram %s error: %s", method, data.get("description"))
    return data


async def send_log(client: httpx.AsyncClient, html_text: str) -> None:
    if not config.LOGGER_ID:
        return
    await tg_call(client, "sendMessage", {"chat_id": config.LOGGER_ID, "text": html_text, "parse_mode": "HTML"})


async def _alert_provider_issue(client: httpx.AsyncClient, slot_id: str, reason: str, msg: str, cooldown_sec: int) -> None:
    target = config.LOGGER_ID or config.OWNER_ID
    if not target:
        return
    note = (
        f"⚠️ <b>AI Provider Alert:</b> <code>{html.escape(slot_id)}</code>\n"
        f"• <b>Reason:</b> <code>{html.escape(reason)}</code>\n"
        f"• <b>Cooldown:</b> <code>{cooldown_sec}s</code>\n"
        f"• <b>Detail:</b> <code>{html.escape(msg[:140])}</code>\n"
        f"<i>Auto-failover switched to next healthy API key.</i>"
    )
    await tg_call(client, "sendMessage", {"chat_id": target, "text": note, "parse_mode": "HTML"})


async def send_reply(
    client: httpx.AsyncClient,
    chat_id: int,
    raw_text: str,
    reply_to: Optional[int] = None,
    already_html: bool = False,
    reply_markup: Optional[dict] = None,
) -> None:
    emoji_map = store.get_emoji_map()
    chunks = [raw_text.strip()] if already_html else chunk_plain_text(raw_text, max_len=3400)
    if not chunks:
        chunks = ["हम्म कुछ बोलने वाली थी, नेटवर्क अटक गया 😅 दोबारा भेजो ना!"]

    for idx, part in enumerate(chunks):
        if already_html:
            html_part = upgrade_html_with_premium_emojis(part, emoji_map, enabled=config.USE_PREMIUM_EMOJIS)
        else:
            html_part = markdown_to_safe_telegram_html(part, emoji_map=emoji_map, use_premium_emojis=config.USE_PREMIUM_EMOJIS)

        payload = {
            "chat_id": chat_id,
            "text": html_part,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_to and idx == 0:
            payload["reply_to_message_id"] = reply_to
            payload["allow_sending_without_reply"] = True
        if reply_markup and idx == len(chunks) - 1:
            payload["reply_markup"] = reply_markup

        res = await tg_call(client, "sendMessage", payload)
        if not res.get("ok") and not already_html:
            plain = {"chat_id": chat_id, "text": strip_basic_markdown(part)}
            if reply_to and idx == 0:
                plain["reply_to_message_id"] = reply_to
                plain["allow_sending_without_reply"] = True
            await tg_call(client, "sendMessage", plain, allow_fallback=False)


async def send_audio_reply(
    client: httpx.AsyncClient,
    chat_id: int,
    mp3_bytes: bytes,
    reply_to: Optional[int] = None,
) -> bool:
    """Send MP3 TTS reply via sendAudio (works on all Telegram clients without ffmpeg)."""
    if not mp3_bytes or not config.TG_API_BASE:
        return False
    data = {
        "chat_id": str(chat_id),
        "title": "Voice Reply",
        "performer": config.BOT_NAME,
    }
    if reply_to:
        data["reply_to_message_id"] = str(reply_to)
    try:
        resp = await client.post(
            f"{config.TG_API_BASE}/sendAudio",
            data=data,
            files={"audio": ("reply.mp3", mp3_bytes, "audio/mpeg")},
            timeout=25.0,
        )
        return bool(resp.json().get("ok"))
    except Exception as exc:
        log.warning("sendAudio TTS failed: %s", exc)
        return False


async def maybe_react_to_message(client: httpx.AsyncClient, chat_id: int, msg_id: int, text: str) -> None:
    if not config.ENABLE_AUTO_REACTIONS:
        return
    if not await asyncio.to_thread(store.get_group_reactions, chat_id):
        return
    emoji = detect_reaction_emoji(text, probability=config.REACTION_PROBABILITY)
    if not emoji:
        return
    await tg_call(
        client,
        "setMessageReaction",
        {"chat_id": chat_id, "message_id": msg_id, "reaction": [{"type": "emoji", "emoji": emoji}]},
        allow_fallback=False,
    )


async def maybe_send_mood_sticker(client: httpx.AsyncClient, chat_id: int, mood: str, reply_to: Optional[int] = None) -> None:
    if not config.ENABLE_STICKER_REPLIES:
        return
    stickers = store.get_stickers()
    fid = stickers.get(mood) or stickers.get("any")
    if not fid:
        return
    payload = {"chat_id": chat_id, "sticker": fid}
    if reply_to:
        payload["reply_to_message_id"] = reply_to
    await tg_call(client, "sendSticker", payload, allow_fallback=False)


async def background_learn_fact(client: httpx.AsyncClient, chat_id: int, user_id: int, member_name: str, text: str) -> None:
    """Save obvious regex facts for free; use tiny AI extraction only when worthwhile."""
    quick = extract_quick_regex_fact(text)
    if quick:
        await asyncio.to_thread(store.add_member_fact, chat_id, user_id, quick)
        return
    if not config.ENABLE_AUTO_FACT_LEARNING or not looks_fact_worthy(text):
        return
    fact = await ai_router.extract_member_fact(client, member_name, text)
    if fact:
        await asyncio.to_thread(store.add_member_fact, chat_id, user_id, fact)


async def sync_group_admins(client: httpx.AsyncClient, chat_id: int) -> None:
    if not config.AUTO_SYNC_ADMINS or not store.should_sync_admins(chat_id):
        return
    store.mark_admins_synced(chat_id)
    data = await tg_call(client, "getChatAdministrators", {"chat_id": chat_id}, allow_fallback=False)
    if not data.get("ok"):
        return
    for adm in data.get("result") or []:
        u = adm.get("user") or {}
        if u and not u.get("is_bot"):
            await asyncio.to_thread(
                store.upsert_group_member, chat_id, u, explicit_status=adm.get("status") or "administrator", touch_seen=False
            )


async def check_live_status(client: httpx.AsyncClient, chat_id: int, user_id: int) -> Optional[str]:
    data = await tg_call(client, "getChatMember", {"chat_id": chat_id, "user_id": user_id}, allow_fallback=False)
    if not data.get("ok"):
        return None
    res = data.get("result") or {}
    st = (res.get("status") or "").lower()
    if st:
        await asyncio.to_thread(store.set_group_member_status, chat_id, user_id, st, res.get("user"))
        return st
    return None


async def is_group_admin_or_owner(client: httpx.AsyncClient, chat_id: int, user_id: int) -> bool:
    if config.OWNER_ID and user_id == config.OWNER_ID:
        return True
    return (await check_live_status(client, chat_id, user_id)) in {"creator", "administrator"}


async def handle_chat_member_update(client: httpx.AsyncClient, upd: dict, is_self: bool = False) -> None:
    chat = upd.get("chat") or {}
    chat_id = chat.get("id")
    if not chat_id or chat.get("type", "") not in {"group", "supergroup"}:
        return
    new_cm = upd.get("new_chat_member") or {}
    user = new_cm.get("user") or {}
    new_status = (new_cm.get("status") or "").lower()
    if is_self:
        if new_status in {"member", "administrator"}:
            await asyncio.to_thread(store.touch_group_activity, chat_id, chat.get("title") or "")
            _track_task(sync_group_admins(client, chat_id))
            _track_task(send_log(client, f"➕ <b>Added to group:</b> {html.escape(chat.get('title') or str(chat_id))} (<code>{chat_id}</code>)"))
        return
    if user and not user.get("is_bot") and new_status:
        await asyncio.to_thread(
            store.upsert_group_member, chat_id, user,
            explicit_status=new_status, touch_seen=(new_status not in {"left", "kicked"}),
        )


async def handle_callback(client: httpx.AsyncClient, cb: dict) -> None:
    cb_id = cb.get("id")
    user_id = (cb.get("from") or {}).get("id", 0)
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    msg_id = msg.get("message_id")
    data = cb.get("data", "")
    if not chat_id:
        return
    if not is_allowed(user_id):
        await tg_call(client, "answerCallbackQuery", {"callback_query_id": cb_id, "text": "Access locked है!", "show_alert": True})
        return
    if data.startswith("mood:"):
        parts = data.split(":")
        scope, requested = (parts[1], parts[2]) if len(parts) == 3 else (("start", parts[1]) if len(parts) == 2 else ("", ""))
        if requested not in VALID_MOODS:
            return
        chosen = await asyncio.to_thread(store.set_mood, user_id, requested, VALID_MOODS)
        markup = start_keyboard(chosen) if scope == "start" else mood_only_keyboard(chosen)
        await asyncio.gather(
            tg_call(client, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Mood set: {MOOD_LABELS[chosen]}"}),
            tg_call(client, "editMessageReplyMarkup", {"chat_id": chat_id, "message_id": msg_id, "reply_markup": markup}),
        )


def _format_ai_status_html() -> str:
    rows = ai_router.get_status_report()
    if not rows:
        return "⚠️ <b>No AI Provider Configured!</b>\nSet <code>GEMINI_API_KEY</code>+<code>GEMINI_MODEL</code>, <code>OPENAI_API_KEY</code>+<code>OPENAI_MODEL</code>, ya <code>GROK_API_KEY</code>+<code>GROK_MODEL</code>."
    lines = [f"🤖 <b>{small_caps('Multi-AI Health')}</b> (Mode: <code>{config.AI_ROUTING_MODE}</code>)"]
    for r in rows:
        icon = "🟢" if r["status"] == "healthy" else ("🟡" if r["status"] == "rate_limit" else "🔴")
        cd = f" • cd: <code>{r['cooldown_sec']}s</code>" if r["cooldown_sec"] > 0 else ""
        lines.append(
            f"{icon} <b>{html.escape(r['slot'].upper())}</b> — <code>{html.escape(r['model'])}</code> ({html.escape(r['key_masked'])})\n"
            f"   status: <code>{html.escape(r['status'])}</code> | ok: <code>{r['ok']}</code> | err: <code>{r['err']}</code> | lat: <code>{r['latency_ms']}ms</code>{cd}"
        )
    return "\n".join(lines)


async def handle_owner_command(client: httpx.AsyncClient, msg: dict, chat_id: int, msg_id: int, cmd: str, arg: str) -> bool:
    if cmd == "/auth":
        if not arg.isdigit():
            await send_reply(client, chat_id, "<b>Use:</b> <code>/auth 123456789</code>", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.set_auth, int(arg), True)
        await send_reply(client, chat_id, f"✅ User <code>{arg}</code> को access मिल गया।", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/unauth":
        if not arg.isdigit():
            await send_reply(client, chat_id, "<b>Use:</b> <code>/unauth 123456789</code>", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.set_auth, int(arg), False)
        await send_reply(client, chat_id, f"🚫 User <code>{arg}</code> का access हट गया।", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/public":
        mode_arg = arg.lower()
        if mode_arg == "on":
            await asyncio.to_thread(store.set_public_mode, True)
            await send_reply(client, chat_id, "🌐 <b>Public Mode ON</b>", reply_to=msg_id, already_html=True)
        elif mode_arg == "off":
            await asyncio.to_thread(store.set_public_mode, False)
            await send_reply(client, chat_id, "🔒 <b>Public Mode OFF</b>", reply_to=msg_id, already_html=True)
        else:
            st = "ON" if store.get_public_mode() else "OFF"
            await send_reply(client, chat_id, f"<b>Public Mode:</b> <code>{st}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/ai":
        await send_reply(client, chat_id, _format_ai_status_html(), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/resetai":
        cleared = ai_router.reset_cooldowns()
        await send_reply(client, chat_id, f"🔄 <b>AI Cooldowns Reset!</b> ({cleared} slots restored)", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/backup":
        target = config.LOGGER_ID or chat_id
        ok = await send_json_backup(client, target)
        await send_reply(client, chat_id, "💾 <b>Backup Sent!</b>" if ok else "⚠️ Backup send fail hua (LOGGER_ID check karo).", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/setsticker":
        rep = msg.get("reply_to_message") or {}
        st_obj = rep.get("sticker") or {}
        mood_key = (arg or "any").strip().lower()
        if not st_obj.get("file_id") or mood_key not in (*VALID_MOODS, "any"):
            await send_reply(client, chat_id, "किसी स्टिकर पर रिप्लाई करके <code>/setsticker masti|sweet|flirty|shayari|any</code> भेजो।", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.set_sticker, mood_key, st_obj["file_id"])
        await send_reply(client, chat_id, f"✅ Sticker saved for mood: <code>{mood_key}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/delsticker":
        if not arg:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/delsticker masti</code> ya <code>/delsticker all</code>", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.remove_sticker, arg)
        await send_reply(client, chat_id, f"🧹 Sticker removed: <code>{html.escape(arg)}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/stickers":
        sm = store.get_stickers()
        txt = "कोई sticker saved नहीं है।" if not sm else "🎭 <b>Saved Stickers:</b> " + ", ".join(f"<code>{html.escape(k)}</code>" for k in sm)
        await send_reply(client, chat_id, txt, reply_to=msg_id, already_html=True)
        return True

    if cmd == "/emojiid":
        found = extract_custom_emojis(msg.get("reply_to_message") or msg)
        if not found:
            await send_reply(client, chat_id, "किसी <b>Telegram Premium Emoji</b> मैसेज पर रिप्लाई करके <code>/emojiid</code> भेजो।", reply_to=msg_id, already_html=True)
            return True
        lines = [f"✨ <b>{small_caps('Detected Premium Emojis')}</b>"]
        for fb, eid in found:
            lines.append(f"• {html.escape(fb)} → <code>{eid}</code>\n  <code>/setemoji {html.escape(fb)} {eid}</code>")
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/setemoji":
        reply_msg = msg.get("reply_to_message")
        parts = arg.split()
        saved = []
        if len(parts) == 2 and is_valid_emoji_id(parts[1]):
            await asyncio.to_thread(store.set_custom_emoji, parts[0], parts[1])
            saved.append((parts[0], parts[1]))
        elif reply_msg:
            detected = extract_custom_emojis(reply_msg)
            if not detected:
                await send_reply(client, chat_id, "उस मैसेज में कोई <b>custom_emoji</b> entity नहीं मिली।", reply_to=msg_id, already_html=True)
                return True
            if len(parts) == 1:
                await asyncio.to_thread(store.set_custom_emoji, parts[0], detected[0][1])
                saved.append((parts[0], detected[0][1]))
            else:
                for fb, eid in detected:
                    await asyncio.to_thread(store.set_custom_emoji, fb, eid)
                    saved.append((fb, eid))
        else:
            await send_reply(client, chat_id, "<b>Use:</b> Premium Emoji मैसेज पर रिप्लाई करके <code>/setemoji</code> या <code>/setemoji 😘 ID</code>", reply_to=msg_id, already_html=True)
            return True
        await send_reply(client, chat_id, "✅ <b>Premium Emoji Saved:</b> " + ", ".join(f"{html.escape(fb)}→<code>{eid}</code>" for fb, eid in saved), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/emojis":
        emap = store.get_emoji_map()
        txt = "अभी कोई Premium Emoji ID सेव नहीं है।" if not emap else "\n".join([f"🎨 <b>{small_caps('Saved Premium Emojis')}</b>"] + [f"• {html.escape(k)} → <code>{v}</code>" for k, v in emap.items()])
        await send_reply(client, chat_id, txt, reply_to=msg_id, already_html=True)
        return True

    if cmd == "/clearemoji":
        if not arg:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/clearemoji 😘</code> ya <code>/clearemoji all</code>", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.remove_custom_emoji, arg.strip())
        await send_reply(client, chat_id, f"🧹 Emoji clear: <code>{html.escape(arg.strip())}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/stats":
        mode, auth_count, msg_count, emoji_count, gm_count, st_count = await asyncio.to_thread(store.stats)
        pub = "ON" if store.get_public_mode() else "OFF"
        provs = ", ".join(p.upper() for p in ai_router.configured_providers()) or "None"
        hub = f"{config.PUBLIC_URL}/hub" if config.PUBLIC_URL.startswith("https://") else "Not set"
        text = (
            f"📊 <b>{small_caps('Bot Status v4')}</b>\n"
            f"• <b>Storage:</b> <code>{html.escape(mode)}</code>\n"
            f"• <b>AI Providers:</b> <code>{html.escape(provs)}</code> ({config.AI_ROUTING_MODE})\n"
            f"• <b>Public Mode:</b> <code>{pub}</code> | <b>Auth Users:</b> <code>{auth_count}</code>\n"
            f"• <b>DM Msgs:</b> <code>{msg_count}</code> | <b>Group Members:</b> <code>{gm_count}</code>\n"
            f"• <b>Premium Emojis:</b> <code>{emoji_count}</code> | <b>Stickers:</b> <code>{st_count}</code>\n"
            f"• <b>HTML Hub:</b> <code>{html.escape(hub)}</code>"
        )
        await send_reply(client, chat_id, text, reply_to=msg_id, already_html=True)
        return True

    return False


async def handle_group_or_game_command(
    client: httpx.AsyncClient,
    msg: dict,
    chat_id: int,
    msg_id: int,
    sender: dict,
    is_group: bool,
    cmd: str,
    arg: str,
) -> bool:
    sender_id = int(sender.get("id", 0))
    sender_full = f"{sender.get('first_name') or ''} {sender.get('last_name') or ''}".strip() or "Friend"
    alert_cb = lambda sid, rsn, em, cd: _alert_provider_issue(client, sid, rsn, em, cd)

    # --- Mini-Games (work in both DM and Groups; offline fallback included!) ---
    if cmd == "/truth":
        prompt = "Give ONE short, playful, safe Hindi/Hinglish Truth question for friends chatting on Telegram (1-2 lines, funny)."
        txt, prov = await ai_router.generate_text(client, sender_id, prompt, "masti", [], is_group=is_group, max_tokens=120, alert_cb=alert_cb)
        if prov in {"none", "exhausted", "failed"}:
            txt = random_truth()
        await send_reply(client, chat_id, f"🎭 <b>Truth:</b> {html.escape(txt)}", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/dare":
        prompt = "Give ONE short, harmless, funny Hindi/Hinglish Dare challenge for friends in a Telegram group (1-2 lines)."
        txt, prov = await ai_router.generate_text(client, sender_id, prompt, "masti", [], is_group=is_group, max_tokens=120, alert_cb=alert_cb)
        if prov in {"none", "exhausted", "failed"}:
            txt = random_dare()
        await send_reply(client, chat_id, f"🔥 <b>Dare:</b> {html.escape(txt)}", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/ship":
        members = await asyncio.to_thread(store.get_group_members, chat_id) if is_group else []
        parts = arg.split()
        if len(parts) >= 2:
            name_a, name_b = parts[0], parts[1]
        elif len(parts) == 1:
            name_a, name_b = sender_full, parts[0]
        elif len(members) >= 2:
            picked = random.sample(members, 2)
            name_a, name_b = picked[0].get("full_name", "A"), picked[1].get("full_name", "B")
        else:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/ship मानव राहुल</code>", reply_to=msg_id, already_html=True)
            return True
        pct = compute_ship_score(name_a, name_b)
        bar = progress_bar(pct)
        line, prov = await ai_router.generate_text(
            client, sender_id,
            f"Write ONE short, funny, sweet Hinglish/Hindi friendship-chemistry line for {name_a} and {name_b} who scored {pct}%!",
            "masti", [], is_group=is_group, max_tokens=80, alert_cb=alert_cb,
        )
        if prov in {"none", "exhausted", "failed"}:
            line = fallback_ship_line(pct)
        msg_html = (
            f"💞 <b>{html.escape(name_a)}</b> × <b>{html.escape(name_b)}</b>\n"
            f"<code>{bar}</code> <b>{pct}%</b>\n"
            f"{html.escape(line)}"
        )
        await send_reply(client, chat_id, msg_html, reply_to=msg_id, already_html=True)
        return True

    if cmd == "/roast":
        members = await asyncio.to_thread(store.get_group_members, chat_id) if is_group else []
        target_info = ""
        target_name = arg.strip()
        rep_user = (msg.get("reply_to_message") or {}).get("from")
        if not target_name and rep_user and not rep_user.get("is_bot"):
            target_name = rep_user.get("first_name") or "Dost"
        if not target_name:
            target_name = sender_full
        matches = find_mentioned_members(target_name, members, limit=1) if members else []
        if matches:
            m = matches[0]
            target_name = m.get("full_name") or target_name
            bits = []
            if m.get("note"):
                bits.append(f"note={m['note']}")
            if m.get("facts"):
                bits.append("facts=" + "; ".join(m["facts"][-3:]))
            if m.get("recent_msgs"):
                bits.append("recent=" + " | ".join(m["recent_msgs"][-2:]))
            target_info = f" Known info: {', '.join(bits)}." if bits else ""
        prompt = (
            f"Give a LIGHT, playful, friendly, zero-hate 2-line Hindi/Hinglish teasing roast for {target_name}.{target_info} "
            "Keep it cute and funny (no slurs, body-shaming, or harsh insults)."
        )
        roast_txt, prov = await ai_router.generate_text(client, sender_id, prompt, "masti", [], is_group=is_group, max_tokens=120, alert_cb=alert_cb)
        if prov in {"none", "exhausted", "failed"}:
            roast_txt = f"अरे {target_name}, तुम तो इतने शांत हो कि नेटवर्क भी तुम्हें देखकर सो जाता है 😂☕"
        await send_reply(client, chat_id, roast_txt, reply_to=msg_id, already_html=False)
        return True

    # --- Group-Only Memory, Leaderboard & Settings Commands ---
    if not is_group:
        return False

    if cmd in {"/top", "/bond"}:
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        if cmd == "/bond":
            m = next((x for x in members if int(x.get("user_id", 0)) == sender_id), None)
            if not m:
                await send_reply(client, chat_id, "पहले थोड़ी गप्पे मारो, फिर बॉन्ड बताती हूँ 😉", reply_to=msg_id, already_html=True)
                return True
            facts = ", ".join(m.get("facts") or []) or "abhi learn ho rahe hain"
            await send_reply(
                client, chat_id,
                f"💕 <b>{html.escape(m.get('full_name') or sender_full)}</b>\n"
                f"• <b>Title:</b> <i>{html.escape(compute_fun_title(m))}</i>\n"
                f"• <b>Messages:</b> <code>{m.get('msg_count', 0)}</code> | <b>Streak:</b> <code>{m.get('streak_days', 0)}d</code>\n"
                f"• <b>Yaad facts:</b> {html.escape(facts)}",
                reply_to=msg_id, already_html=True,
            )
            return True
        await send_reply(client, chat_id, format_leaderboard(members), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/members":
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        if not members:
            await send_reply(client, chat_id, "अभी कोई मेंबर सेव नहीं है 😅 एक बार 'हाय' बोल दें तो याद कर लूँगी!", reply_to=msg_id, already_html=True)
            return True
        active = [m for m in members if is_active_status(m.get("status", "member"))]
        gone = [m for m in members if not is_active_status(m.get("status", "member"))]
        lines = [f"👥 <b>{small_caps('Remembered Members')}</b> (Active: <b>{len(active)}</b> | Left: <b>{len(gone)}</b>)"]
        for m in active[:50]:
            uname = f" (@{html.escape(m['username'])})" if m.get("username") else ""
            tag = " [Admin]" if m.get("status") in {"creator", "administrator"} else ""
            lines.append(f"• <b>{html.escape(m.get('full_name') or 'Unknown')}</b>{uname}{tag} — {m.get('msg_count', 0)} msgs")
        if gone:
            lines.append("\n<b>Left / Removed:</b> " + ", ".join(html.escape(m.get("full_name") or "User") for m in gone[:15]))
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/member":
        if not arg:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/member मानव</code>", reply_to=msg_id, already_html=True)
            return True
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        matches = find_mentioned_members(arg, members, limit=1)
        if not matches:
            await send_reply(client, chat_id, f"<b>{html.escape(arg)}</b> अभी मेरी लिस्ट में नहीं है 😂 एक बार मैसेज करेगा तो याद रख लूँगी!", reply_to=msg_id, already_html=True)
            return True
        m = matches[0]
        st = (await check_live_status(client, chat_id, int(m["user_id"]))) or m.get("status") or "member"
        uname = f" (@{html.escape(m['username'])})" if m.get("username") else ""
        lines = [
            f"🕵️ <b>{html.escape(m.get('full_name') or 'Unknown')}</b>{uname}",
            f"• <b>Status:</b> <code>{html.escape(status_label(st))}</code> | <i>{html.escape(compute_fun_title(m))}</i>",
            f"• <b>Messages:</b> <code>{m.get('msg_count', 0)}</code> | <b>Streak:</b> <code>{m.get('streak_days', 0)}d</code>",
        ]
        if m.get("birthday"):
            lines.append(f"• <b>Birthday:</b> 🎂 <code>{html.escape(m['birthday'])}</code>")
        if m.get("note"):
            lines.append(f"• <b>Note:</b> {html.escape(m['note'])}")
        if m.get("facts"):
            lines.append("• <b>Auto-learned facts:</b> " + " | ".join(html.escape(x) for x in m["facts"][-4:]))
        if m.get("recent_msgs"):
            lines.append("• <b>Recent chats:</b> " + " | ".join(html.escape(x[:55]) for x in m["recent_msgs"][-3:]))
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/note":
        rep_user = (msg.get("reply_to_message") or {}).get("from")
        if rep_user and not rep_user.get("is_bot") and arg:
            await asyncio.to_thread(store.upsert_group_member, chat_id, rep_user, touch_seen=False)
            await asyncio.to_thread(store.set_member_note, chat_id, int(rep_user["id"]), arg)
            await send_reply(client, chat_id, f"📝 याद कर लिया! <b>{html.escape(rep_user.get('first_name') or 'Member')}</b>: {html.escape(arg)}", reply_to=msg_id, already_html=True)
            return True
        parts = arg.split(maxsplit=1)
        if len(parts) < 2:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/note मानव क्रिकेट लवर है</code> (या reply करके <code>/note बात</code>)", reply_to=msg_id, already_html=True)
            return True
        matches = find_mentioned_members(parts[0], await asyncio.to_thread(store.get_group_members, chat_id), limit=1)
        if not matches:
            await send_reply(client, chat_id, f"<b>{html.escape(parts[0])}</b> लिस्ट में नहीं है — उसके मैसेज पर reply करके <code>/note</code> लिखो!", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.set_member_note, chat_id, int(matches[0]["user_id"]), parts[1])
        await send_reply(client, chat_id, f"📝 सेव हो गया! <b>{html.escape(matches[0].get('full_name') or 'Member')}</b>: {html.escape(parts[1])}", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/setbday":
        rep_user = (msg.get("reply_to_message") or {}).get("from")
        parts = arg.split()
        target_uid, target_name, raw_date = 0, "", ""
        if len(parts) == 1:
            raw_date = parts[0]
            target_u = rep_user if (rep_user and not rep_user.get("is_bot")) else sender
            target_uid = int(target_u["id"])
            target_name = target_u.get("first_name") or "Member"
            await asyncio.to_thread(store.upsert_group_member, chat_id, target_u, touch_seen=False)
        elif len(parts) >= 2:
            raw_date = parts[1]
            matches = find_mentioned_members(parts[0], await asyncio.to_thread(store.get_group_members, chat_id), limit=1)
            if matches:
                target_uid = int(matches[0]["user_id"])
                target_name = matches[0].get("full_name") or parts[0]
        bday = parse_birthday(raw_date)
        if not target_uid or not bday:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/setbday 15-08</code> या <code>/setbday मानव 15-08</code> (DD-MM)", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.set_member_birthday, chat_id, target_uid, bday)
        await send_reply(client, chat_id, f"🎂 <b>{html.escape(target_name)}</b> का बर्थडे सेव: <code>{bday}</code> (IST)", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/bdays":
        mems = [m for m in await asyncio.to_thread(store.get_group_members, chat_id) if m.get("birthday")]
        if not mems:
            await send_reply(client, chat_id, "अभी कोई बर्थडे सेव नहीं है। लिखो: <code>/setbday 15-08</code> 🎂", reply_to=msg_id, already_html=True)
            return True
        lines = [f"🎂 <b>{small_caps('Saved Birthdays')}</b>"] + [f"• <b>{html.escape(m.get('full_name') or 'Member')}</b> — <code>{m['birthday']}</code>" for m in sorted(mems, key=lambda x: (x["birthday"][3:], x["birthday"][:2]))]
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/autoreply":
        if not await is_group_admin_or_owner(client, chat_id, sender_id):
            await send_reply(client, chat_id, "ये कमांड सिर्फ admin/owner के लिए है 😉", reply_to=msg_id, already_html=True)
            return True
        if arg.lower() in {"on", "off"}:
            on = arg.lower() == "on"
            await asyncio.to_thread(store.set_group_autoreply, chat_id, on)
            await send_reply(client, chat_id, f"Auto-Reply <b>{'ON' if on else 'OFF'}</b>", reply_to=msg_id, already_html=True)
        else:
            await send_reply(client, chat_id, f"<b>Auto-Reply:</b> <code>{'ON' if store.get_group_autoreply(chat_id) else 'OFF'}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/reactions":
        if not await is_group_admin_or_owner(client, chat_id, sender_id):
            await send_reply(client, chat_id, "ये कमांड सिर्फ admin/owner के लिए है 😉", reply_to=msg_id, already_html=True)
            return True
        if arg.lower() in {"on", "off"}:
            on = arg.lower() == "on"
            await asyncio.to_thread(store.set_group_reactions, chat_id, on)
            await send_reply(client, chat_id, f"Auto Reactions <b>{'ON' if on else 'OFF'}</b>", reply_to=msg_id, already_html=True)
        else:
            await send_reply(client, chat_id, f"<b>Auto Reactions:</b> <code>{'ON' if store.get_group_reactions(chat_id) else 'OFF'}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/forgetgroup":
        if not await is_group_admin_or_owner(client, chat_id, sender_id):
            await send_reply(client, chat_id, "ये कमांड सिर्फ admin/owner के लिए है 😉", reply_to=msg_id, already_html=True)
            return True
        wipe_all = arg.strip().lower() == "all"
        await asyncio.to_thread(store.clear_group_memory, chat_id, wipe_all)
        await send_reply(client, chat_id, "🧹 ग्रुप की चैट बातें " + ("और मेंबर लिस्ट दोनों " if wipe_all else "") + "क्लियर हो गईं!", reply_to=msg_id, already_html=True)
        return True

    return False


async def handle_message(client: httpx.AsyncClient, msg: dict) -> None:
    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    chat_type = chat.get("type", "private")
    chat_title = chat.get("title") or ""
    msg_id = msg.get("message_id")
    is_group = chat_type in {"group", "supergroup"}
    if not chat_id:
        return

    if is_group:
        if msg.get("new_chat_members"):
            for m_user in msg["new_chat_members"]:
                if not m_user.get("is_bot"):
                    await asyncio.to_thread(store.upsert_group_member, chat_id, m_user, explicit_status="member")
        if msg.get("left_chat_member"):
            lu = msg["left_chat_member"]
            if not lu.get("is_bot"):
                await asyncio.to_thread(store.set_group_member_status, chat_id, int(lu.get("id", 0)), "left", lu)

    sender = msg.get("from") or {}
    if not sender or sender.get("is_bot"):
        return

    user_id = int(sender.get("id", 0))
    first_name = sender.get("first_name") or "Jaan"
    sender_full = f"{sender.get('first_name') or ''} {sender.get('last_name') or ''}".strip() or first_name
    sender_uname = (sender.get("username") or "").strip().lstrip("@")
    text = (msg.get("text") or "").strip()
    caption = (msg.get("caption") or "").strip()
    has_photo = bool(msg.get("photo"))
    voice_obj = msg.get("voice") or msg.get("audio")
    has_voice = bool(voice_obj and voice_obj.get("file_id"))

    is_cmd = text.startswith("/")
    cmd, arg = "", ""
    if is_cmd:
        parts = text.split(maxsplit=1)
        cmd = parts[0].split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

    # Track every group member, activity timestamp, reaction & auto-facts silently
    if is_group:
        await asyncio.to_thread(store.touch_group_activity, chat_id, chat_title)
        _track_task(sync_group_admins(client, chat_id))
        mem_txt = text if (text and not is_cmd) else (caption or ("[photo]" if has_photo else ("[voice]" if has_voice else None)))
        await asyncio.to_thread(store.upsert_group_member, chat_id, sender, message_text=mem_txt, touch_seen=True)
        if mem_txt:
            await asyncio.to_thread(store.append_group_log, chat_id, user_id, sender_full, sender_uname, mem_txt)
        if text and not is_cmd:
            _track_task(maybe_react_to_message(client, chat_id, msg_id, text))
            _track_task(background_learn_fact(client, chat_id, user_id, sender_full, text))

    # Owner commands (before access gate so owner can always manage)
    if is_cmd and config.OWNER_ID and user_id == config.OWNER_ID:
        if await handle_owner_command(client, msg, chat_id, msg_id, cmd, arg):
            return

    if not is_allowed(user_id):
        if not is_group:
            locked = f"🔒 <b>{html.escape(config.BOT_NAME)}</b>\n\nये बॉट अभी <b>private mode</b> में है।\n• <b>User ID:</b> <code>{user_id}</code>"
            await send_reply(client, chat_id, locked, reply_to=msg_id, already_html=True, reply_markup=owner_request_keyboard())
        return

    # ONLY /start displays HTML URL buttons & HTML Hub WebApp
    if is_cmd and cmd == "/start":
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        welcome = format_welcome_card(
            config.BOT_NAME, first_name, MOOD_LABELS[mood],
            providers=ai_router.configured_providers(),
            emoji_map=store.get_emoji_map(),
            use_premium_emojis=config.USE_PREMIUM_EMOJIS,
        )
        await send_reply(client, chat_id, welcome, reply_to=msg_id, already_html=True, reply_markup=start_keyboard(mood))
        if not is_group:
            _track_task(send_log(client, f"✨ <b>New /start:</b> {html.escape(first_name)} (<code>{user_id}</code>)"))
        return

    if is_cmd and cmd == "/mood":
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        await send_reply(client, chat_id, f"बताओ आज कौन सा मूड चाहिए? अभी: <b>{html.escape(MOOD_LABELS[mood])}</b> 😉", reply_to=msg_id, already_html=True, reply_markup=mood_only_keyboard(mood))
        return

    if is_cmd and cmd == "/help":
        await send_reply(
            client, chat_id,
            "सीधा टेक्स्ट, <b>फोटो</b> या <b>वॉयस नोट</b> भेजो!\n"
            "• <b>Games:</b> <code>/roast</code> • <code>/ship</code> • <code>/truth</code> • <code>/dare</code> • <code>/top</code> • <code>/bond</code>\n"
            "• <b>Memory:</b> <code>/members</code> • <code>/member नाम</code> • <code>/note नाम बात</code> • <code>/setbday DD-MM</code> • <code>/bdays</code>\n"
            "• <b>Controls:</b> <code>/mood</code> • <code>/reset</code> • <code>/autoreply on|off</code> • <code>/reactions on|off</code> • <code>/start</code>",
            reply_to=msg_id, already_html=True,
        )
        return

    if is_cmd and cmd == "/reset":
        if is_group:
            await asyncio.to_thread(store.clear_group_memory, chat_id, False)
            await send_reply(client, chat_id, "ग्रुप की पुरानी बातें साफ 😉 मेंबर नाम और फैक्ट्स अभी भी याद हैं!", reply_to=msg_id, already_html=True)
        else:
            await asyncio.to_thread(store.reset_history, user_id)
            await send_reply(client, chat_id, "एकदम फ्रेश स्टार्ट 😉 बताओ क्या चल रहा है?", reply_to=msg_id, already_html=True)
        return

    if is_cmd and await handle_group_or_game_command(client, msg, chat_id, msg_id, sender, is_group, cmd, arg):
        return

    # Flood guard (only before AI-consuming actions)
    is_owner = bool(config.OWNER_ID and user_id == config.OWNER_ID)
    alert_cb = lambda sid, rsn, em, cd: _alert_provider_issue(client, sid, rsn, em, cd)

    # --- Photo Vision Handling ---
    if has_photo and config.ENABLE_VISION:
        if is_group:
            rep_id = ((msg.get("reply_to_message") or {}).get("from") or {}).get("id")
            mentioned = bool(BOT_USERNAME and f"@{BOT_USERNAME.lower()}" in caption.lower())
            if not ((BOT_ID and rep_id == BOT_ID) or mentioned):
                return
        ok, reason, notify = flood_guard.check(user_id, chat_id, is_group=is_group, is_owner=is_owner)
        if not ok:
            if notify:
                await send_reply(client, chat_id, "अरे थोड़ा धीरे भेजो ना, आँखें थक गईं 😂 कुछ सेकंड रुको!", reply_to=msg_id, already_html=True)
            return
        picked = pick_best_photo(msg)
        if not picked:
            return
        dl = await download_tg_file_bytes(client, picked[0])
        if not dl:
            await send_reply(client, chat_id, "ये फोटो थोड़ी बड़ी है या डाउनलोड नहीं हुई 😅 दोबारा भेजो ना!", reply_to=msg_id, already_html=True)
            return
        _track_task(tg_call(client, "sendChatAction", {"chat_id": chat_id, "action": "typing"}))
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        reply, _ = await ai_router.describe_image(client, user_id, dl[0], dl[1], caption, mood, is_group=is_group, alert_cb=alert_cb)
        await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False)
        return

    # --- Voice Note STT + Optional TTS Audio Reply ---
    if has_voice and config.ENABLE_VOICE_STT:
        if is_group:
            rep_id = ((msg.get("reply_to_message") or {}).get("from") or {}).get("id")
            mentioned = bool(BOT_USERNAME and f"@{BOT_USERNAME.lower()}" in caption.lower())
            if not ((BOT_ID and rep_id == BOT_ID) or mentioned):
                return
        ok, reason, notify = flood_guard.check(user_id, chat_id, is_group=is_group, is_owner=is_owner)
        if not ok:
            if notify:
                await send_reply(client, chat_id, "थोड़ा साँस लो 😂 कुछ सेकंड बाद वॉयस भेजना!", reply_to=msg_id, already_html=True)
            return
        dl = await download_tg_file_bytes(client, voice_obj["file_id"])
        if not dl:
            await send_reply(client, chat_id, "ये वॉयस नोट बड़ा है या खुल नहीं पाया 😅 लिखकर बोल दोगे?", reply_to=msg_id, already_html=True)
            return
        _track_task(tg_call(client, "sendChatAction", {"chat_id": chat_id, "action": "typing"}))
        transcript, _ = await ai_router.transcribe_audio(client, dl[0], dl[1])
        if not transcript:
            await send_reply(client, chat_id, "अरे तुम्हारी आवाज़ ठीक से सुनाई नहीं दी 😅 थोड़ा साफ बोलो या लिख दो!", reply_to=msg_id, already_html=True)
            return
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        hist = [] if is_group else await asyncio.to_thread(store.get_history, user_id)
        reply, _ = await ai_router.generate_text(client, user_id, transcript, mood, hist, is_group=is_group, alert_cb=alert_cb)
        await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False)
        if not is_group:
            await asyncio.to_thread(store.save_message, user_id, "user", transcript)
            await asyncio.to_thread(store.save_message, user_id, "model", reply)
        if config.ENABLE_VOICE_TTS:
            mp3 = await synthesize_tts_mp3(reply)
            if mp3:
                await send_audio_reply(client, chat_id, mp3, reply_to=msg_id)
        return

    # --- Sticker fun echo if no text ---
    if msg.get("sticker") and not is_group:
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        await maybe_send_mood_sticker(client, chat_id, mood, reply_to=msg_id)
        return

    if not text:
        return

    # --- Determine whether to reply to text message ---
    prompt_text = text
    if is_group:
        members_cache = await asyncio.to_thread(store.get_group_members, chat_id)
        if cmd == "/ask":
            if not arg:
                await send_reply(client, chat_id, "पूछो ना, जैसे: <code>/ask मानव क्या करता है?</code>", reply_to=msg_id, already_html=True)
                return
            prompt_text = arg
        elif is_cmd:
            return
        else:
            rep_id = ((msg.get("reply_to_message") or {}).get("from") or {}).get("id")
            is_reply_to_me = bool(BOT_ID and rep_id == BOT_ID)
            mentioned = bool(BOT_USERNAME and f"@{BOT_USERNAME.lower()}" in text.lower())
            auto_ok = await asyncio.to_thread(store.get_group_autoreply, chat_id) and should_auto_reply_in_group(text, members_cache)
            if not (is_reply_to_me or mentioned or auto_ok):
                return
            if mentioned:
                prompt_text = re.sub(rf"@{re.escape(BOT_USERNAME)}", "", text, flags=re.IGNORECASE).strip()
            prompt_text = prompt_text or "Hi!"
    elif is_cmd and cmd == "/ask":
        prompt_text = arg or "Hi!"
    elif is_cmd:
        return

    ok, reason, notify = flood_guard.check(user_id, chat_id, is_group=is_group, is_owner=is_owner)
    if not ok:
        if notify:
            await send_reply(client, chat_id, "थोड़ा धीरे टाइप करो बॉस 😂 कुछ सेकंड में जवाब दूँगी!", reply_to=msg_id, already_html=True)
        return

    lock_key = chat_id if is_group else user_id
    async with _chat_locks[lock_key]:
        _track_task(tg_call(client, "sendChatAction", {"chat_id": chat_id, "action": "typing"}))
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        if is_group:
            members = await asyncio.to_thread(store.get_group_members, chat_id)
            group_log = await asyncio.to_thread(store.get_group_log, chat_id)
            mentioned_members = find_mentioned_members(prompt_text, members, limit=4)
            live_statuses: Dict[int, str] = {}
            if mentioned_members and is_member_presence_question(prompt_text):
                checks = await asyncio.gather(
                    *(check_live_status(client, chat_id, int(m["user_id"])) for m in mentioned_members),
                    return_exceptions=True,
                )
                for m, res in zip(mentioned_members, checks):
                    if isinstance(res, str) and res:
                        live_statuses[int(m["user_id"])] = res
            gctx = build_group_context_block(
                chat_title=chat_title, sender_name=sender_full, members=members,
                group_log=group_log, mentioned_members=mentioned_members,
                live_statuses=live_statuses, max_directory=config.MAX_GROUP_MEMBERS_IN_CONTEXT,
            )
            tag = f"{sender_full}" + (f" (@{sender_uname})" if sender_uname else "")
            reply, _ = await ai_router.generate_text(
                client, user_id, f"[{tag}]: {prompt_text}", mood,
                history=[], is_group=True, group_context=gctx, alert_cb=alert_cb,
            )
            await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False)
            await asyncio.to_thread(store.append_group_log, chat_id, BOT_ID or 0, "GF Bot", BOT_USERNAME, reply)
        else:
            history = await asyncio.to_thread(store.get_history, user_id)
            reply, _ = await ai_router.generate_text(
                client, user_id, prompt_text, mood, history, alert_cb=alert_cb
            )
            await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False)
            await asyncio.to_thread(store.save_message, user_id, "user", prompt_text)
            await asyncio.to_thread(store.save_message, user_id, "model", reply)
            if random.random() < 0.12:
                _track_task(maybe_send_mood_sticker(client, chat_id, mood))


async def polling_loop(api_client: httpx.AsyncClient) -> None:
    global BOT_ID, BOT_USERNAME
    if not config.BOT_TOKEN:
        log.error("BOT_TOKEN missing — web server up, polling skipped.")
        return
    me = await tg_call(api_client, "getMe", {})
    if me.get("ok"):
        BOT_ID = me["result"]["id"]
        BOT_USERNAME = me["result"].get("username", "")
        log.info("v4 Multi-AI online as @%s | storage=%s | providers=%s", BOT_USERNAME, store.mode, ai_router.configured_providers())
        _track_task(send_log(api_client, f"🚀 <b>{html.escape(config.BOT_NAME)} v4 Multi-AI Online</b>\n• Bot: @{html.escape(BOT_USERNAME)}\n• Storage: <code>{html.escape(store.mode)}</code>\n• Providers: <code>{html.escape(', '.join(ai_router.configured_providers()) or 'None')}</code>"))
    await tg_call(api_client, "deleteWebhook", {"drop_pending_updates": True})

    async with httpx.AsyncClient(timeout=45.0) as poll_client:
        offset = 0
        while True:
            try:
                resp = await poll_client.get(
                    f"{config.TG_API_BASE}/getUpdates",
                    params={
                        "offset": offset, "timeout": 25,
                        "allowed_updates": ["message", "callback_query", "chat_member", "my_chat_member"],
                    },
                )
                data = resp.json()
                if not data.get("ok"):
                    if data.get("error_code") == 409:
                        log.warning("409 Conflict: duplicate instance using BOT_TOKEN.")
                    await asyncio.sleep(3)
                    continue
                for upd in data.get("result", []):
                    uid = upd["update_id"]
                    offset = uid + 1
                    if not _mark_update_seen(uid):
                        continue
                    if "callback_query" in upd:
                        _track_task(handle_callback(api_client, upd["callback_query"]))
                    elif "chat_member" in upd:
                        _track_task(handle_chat_member_update(api_client, upd["chat_member"], is_self=False))
                    elif "my_chat_member" in upd:
                        _track_task(handle_chat_member_update(api_client, upd["my_chat_member"], is_self=True))
                    elif "message" in upd:
                        _track_task(handle_message(api_client, upd["message"]))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                log.warning("Polling error: %s", exc)
                await asyncio.sleep(2.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _api_client_ref
    limits = httpx.Limits(max_keepalive_connections=24, max_connections=60)
    async with httpx.AsyncClient(limits=limits) as api_client:
        _api_client_ref = api_client
        poll_task = asyncio.create_task(polling_loop(api_client))
        sched_task = asyncio.create_task(run_scheduler_loop(api_client, send_reply))
        try:
            yield
        finally:
            poll_task.cancel()
            sched_task.cancel()
            await asyncio.gather(poll_task, sched_task, return_exceptions=True)
            if _active_tasks:
                await asyncio.gather(*list(_active_tasks), return_exceptions=True)
            _api_client_ref = None
            store.close()


app = FastAPI(title=config.BOT_NAME, lifespan=lifespan)


@app.get("/")
async def health():
    return {
        "status": "ok",
        "version": "4.0-multi-ai",
        "bot": BOT_USERNAME or "starting",
        "storage": store.mode,
        "providers": ai_router.configured_providers(),
        "routing_mode": config.AI_ROUTING_MODE,
        "hub_url": f"{config.PUBLIC_URL}/hub" if config.PUBLIC_URL.startswith("https://") else None,
    }


@app.get("/hub", response_class=HTMLResponse)
async def html_hub():
    return HTMLResponse(content=render_hub_html(BOT_USERNAME))


@app.get("/api/hub/state")
async def hub_state(request: Request):
    _require_owner_webapp(request)
    mode, auth_count, msg_count, emoji_count, gm_count, st_count = await asyncio.to_thread(store.stats)
    groups = await asyncio.to_thread(store.list_known_groups)
    gm_map = {str(g["chat_id"]): await asyncio.to_thread(store.get_group_members, int(g["chat_id"])) for g in groups}
    return JSONResponse({
        "storage": mode,
        "public_mode": store.get_public_mode(),
        "routing_mode": config.AI_ROUTING_MODE,
        "ai_providers": ai_router.get_status_report(),
        "stats": {
            "auth_users": auth_count,
            "dm_messages": msg_count,
            "group_members": gm_count,
            "emojis": emoji_count,
            "stickers": st_count,
        },
        "groups": groups,
        "group_members": gm_map,
    })


@app.post("/api/hub/action")
async def hub_action(request: Request):
    _require_owner_webapp(request)
    body = await request.json()
    action = (body.get("action") or "").strip()
    if action == "toggle_public":
        new_val = not store.get_public_mode()
        await asyncio.to_thread(store.set_public_mode, new_val)
        return {"ok": True, "message": f"Public Mode {'ON' if new_val else 'OFF'}"}
    if action == "reset_ai":
        n = ai_router.reset_cooldowns()
        return {"ok": True, "message": f"AI Cooldowns reset ({n} slots)"}
    if action == "backup":
        target = config.LOGGER_ID or config.OWNER_ID
        if not _api_client_ref or not target:
            return {"ok": False, "message": "Client or LOGGER_ID missing"}
        ok = await send_json_backup(_api_client_ref, target)
        return {"ok": ok, "message": "Backup sent to Telegram!" if ok else "Backup upload failed"}
    if action == "toggle_autoreply":
        cid = int(body.get("chat_id", 0))
        new_val = not store.get_group_autoreply(cid)
        await asyncio.to_thread(store.set_group_autoreply, cid, new_val)
        return {"ok": True, "message": f"Auto-Reply {'ON' if new_val else 'OFF'}"}
    if action == "toggle_reactions":
        cid = int(body.get("chat_id", 0))
        new_val = not store.get_group_reactions(cid)
        await asyncio.to_thread(store.set_group_reactions, cid, new_val)
        return {"ok": True, "message": f"Reactions {'ON' if new_val else 'OFF'}"}
    raise HTTPException(status_code=400, detail="Unknown action")
