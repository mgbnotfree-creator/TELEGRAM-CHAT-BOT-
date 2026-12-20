"""Main entry point: FastAPI (/ & /hub) + fast concurrent Telegram bot with Group Member Memory."""

import asyncio
import html
import logging
import re
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Dict, Optional, Set

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

import config
from ai_client import VALID_MOODS, ask_gemini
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
from group_memory import (
    build_group_context_block,
    find_mentioned_members,
    is_active_status,
    is_member_presence_question,
    should_auto_reply_in_group,
    status_label,
)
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
        log.info("Retrying %s without button styles.", method)
        return await tg_call(client, method, retry, allow_fallback=True)

    if (
        ("custom_emoji" in desc or "document_invalid" in desc or "emoji" in desc)
        and ("text" in payload and "<tg-emoji" in payload["text"])
    ):
        retry = dict(payload)
        retry["text"] = strip_tg_emoji_tags(payload["text"])
        log.info("Retrying %s with fallback standard emojis.", method)
        return await tg_call(client, method, retry, allow_fallback=False)

    if ("parse entities" in desc or "entity" in desc) and payload.get("parse_mode"):
        retry = dict(payload)
        retry.pop("parse_mode", None)
        if "text" in retry:
            retry["text"] = re.sub(r"<[^>]+>", "", strip_tg_emoji_tags(retry["text"]))
        log.info("Retrying %s without parse_mode.", method)
        return await tg_call(client, method, retry, allow_fallback=False)

    log.warning("Telegram %s error: %s", method, data.get("description"))
    return data


async def send_log(client: httpx.AsyncClient, html_text: str) -> None:
    if not config.LOGGER_ID:
        return
    await tg_call(client, "sendMessage", {"chat_id": config.LOGGER_ID, "text": html_text, "parse_mode": "HTML"})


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


async def sync_group_admins(client: httpx.AsyncClient, chat_id: int) -> None:
    if not config.AUTO_SYNC_ADMINS or not store.should_sync_admins(chat_id):
        return
    store.mark_admins_synced(chat_id)
    data = await tg_call(client, "getChatAdministrators", {"chat_id": chat_id}, allow_fallback=False)
    if not data.get("ok"):
        return
    for adm in data.get("result") or []:
        u = adm.get("user") or {}
        st = adm.get("status") or "administrator"
        if u and not u.get("is_bot"):
            await asyncio.to_thread(store.upsert_group_member, chat_id, u, explicit_status=st, touch_seen=False)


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
            _track_task(sync_group_admins(client, chat_id))
            _track_task(send_log(client, f"➕ <b>Added to group:</b> {html.escape(chat.get('title') or str(chat_id))} (<code>{chat_id}</code>)"))
        return

    if user and not user.get("is_bot") and new_status:
        await asyncio.to_thread(
            store.upsert_group_member, chat_id, user,
            explicit_status=new_status, touch_seen=(new_status not in {"left", "kicked"}),
        )


def _describe_non_text_for_memory(msg: dict) -> Optional[str]:
    cap = (msg.get("caption") or "").strip()
    if cap:
        return f"[media] {cap[:220]}"
    if msg.get("photo"):
        return "[photo bheja]"
    if msg.get("video") or msg.get("video_note"):
        return "[video bheja]"
    if msg.get("sticker"):
        em = (msg["sticker"] or {}).get("emoji") or ""
        return f"[sticker {em}]".strip()
    if msg.get("voice") or msg.get("audio"):
        return "[voice/audio bheja]"
    return None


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
        if len(parts) == 3:
            scope, requested = parts[1], parts[2]
        elif len(parts) == 2:
            scope, requested = "start", parts[1]
        else:
            return
        if requested not in VALID_MOODS:
            return
        chosen = await asyncio.to_thread(store.set_mood, user_id, requested, VALID_MOODS)
        markup = start_keyboard(chosen) if scope == "start" else mood_only_keyboard(chosen)
        await asyncio.gather(
            tg_call(client, "answerCallbackQuery", {"callback_query_id": cb_id, "text": f"Mood set: {MOOD_LABELS[chosen]}"}),
            tg_call(client, "editMessageReplyMarkup", {"chat_id": chat_id, "message_id": msg_id, "reply_markup": markup}),
        )


async def handle_owner_command(
    client: httpx.AsyncClient,
    msg: dict,
    chat_id: int,
    msg_id: int,
    cmd: str,
    arg: str,
) -> bool:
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
            await send_reply(client, chat_id, "🌐 <b>Public Mode ON</b> — अब कोई भी चैट कर सकता है।", reply_to=msg_id, already_html=True)
        elif mode_arg == "off":
            await asyncio.to_thread(store.set_public_mode, False)
            await send_reply(client, chat_id, "🔒 <b>Public Mode OFF</b> — सिर्फ owner और <code>/auth</code> users।", reply_to=msg_id, already_html=True)
        else:
            st = "ON" if store.get_public_mode() else "OFF"
            await send_reply(client, chat_id, f"<b>Public Mode:</b> <code>{st}</code>\nUse: <code>/public on</code> या <code>/public off</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/emojiid":
        target = msg.get("reply_to_message") or msg
        found = extract_custom_emojis(target)
        if not found:
            await send_reply(client, chat_id, "किसी <b>Telegram Premium Emoji</b> वाले मैसेज पर रिप्लाई करके <code>/emojiid</code> भेजो।", reply_to=msg_id, already_html=True)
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
            await send_reply(client, chat_id, "<b>Use:</b>\n1. Premium Emoji वाले मैसेज पर रिप्लाई करके <code>/setemoji</code>\n2. या <code>/setemoji 😘 1234567890123</code>", reply_to=msg_id, already_html=True)
            return True
        preview = "\n".join(f"• {html.escape(fb)} → <code>{eid}</code>" for fb, eid in saved)
        await send_reply(client, chat_id, f"✅ <b>Premium Emoji Saved!</b>\n{preview}", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/emojis":
        emap = store.get_emoji_map()
        if not emap:
            await send_reply(client, chat_id, "अभी कोई Premium Emoji ID सेव नहीं है।", reply_to=msg_id, already_html=True)
            return True
        lines = [f"🎨 <b>{small_caps('Saved Premium Emojis')}</b>"]
        for fb, eid in emap.items():
            lines.append(f"• {html.escape(fb)} → <code>{eid}</code>")
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/clearemoji":
        if not arg:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/clearemoji 😘</code> या <code>/clearemoji all</code>", reply_to=msg_id, already_html=True)
            return True
        await asyncio.to_thread(store.remove_custom_emoji, arg.strip())
        await send_reply(client, chat_id, f"🧹 Emoji mapping clear: <code>{html.escape(arg.strip())}</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/stats":
        mode, auth_count, msg_count, emoji_count, gm_count = await asyncio.to_thread(store.stats)
        pub = "ON" if store.get_public_mode() else "OFF"
        hub = f"{config.PUBLIC_URL}/hub" if config.PUBLIC_URL.startswith("https://") else "Not set"
        text = (
            f"📊 <b>{small_caps('Bot Status')}</b>\n"
            f"• <b>Storage:</b> <code>{html.escape(mode)}</code>\n"
            f"• <b>Model:</b> <code>{html.escape(config.GEMINI_MODEL or 'Missing')}</code>\n"
            f"• <b>Public Mode:</b> <code>{pub}</code>\n"
            f"• <b>Authorized Users:</b> <code>{auth_count}</code>\n"
            f"• <b>DM Saved Messages:</b> <code>{msg_count}</code>\n"
            f"• <b>Group Members Tracked:</b> <code>{gm_count}</code>\n"
            f"• <b>Premium Emojis:</b> <code>{emoji_count}</code>\n"
            f"• <b>HTML Hub:</b> <code>{html.escape(hub)}</code>"
        )
        await send_reply(client, chat_id, text, reply_to=msg_id, already_html=True)
        return True

    return False


async def handle_group_memory_command(
    client: httpx.AsyncClient,
    msg: dict,
    chat_id: int,
    msg_id: int,
    sender_id: int,
    cmd: str,
    arg: str,
) -> bool:
    if cmd == "/members":
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        if not members:
            await send_reply(client, chat_id, "अभी तक इस ग्रुप में किसी का नाम सेव नहीं हुआ है 😅 सब लोग एक बार 'हाय' बोल दें तो याद कर लूँगी!", reply_to=msg_id, already_html=True)
            return True
        active = [m for m in members if is_active_status(m.get("status", "member"))]
        gone = [m for m in members if not is_active_status(m.get("status", "member"))]
        lines = [f"👥 <b>{small_caps('Remembered Members')}</b> (Active: <b>{len(active)}</b> | Left/Removed: <b>{len(gone)}</b>)"]
        for m in active[:60]:
            uname = f" (@{html.escape(m['username'])})" if m.get("username") else ""
            tag = " [Admin]" if m.get("status") in {"creator", "administrator"} else ""
            lines.append(f"• <b>{html.escape(m.get('full_name') or 'Unknown')}</b>{uname}{tag} — msgs: {m.get('msg_count', 0)}")
        if len(active) > 60:
            lines.append(f"<i>...aur {len(active) - 60} aur members saved hain.</i>")
        if gone:
            lines.append("\n<b>Left / Removed:</b>")
            for m in gone[:20]:
                uname = f" (@{html.escape(m['username'])})" if m.get("username") else ""
                lines.append(f"• {html.escape(m.get('full_name') or 'Unknown')}{uname} — {m.get('status')}")
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/member":
        if not arg:
            await send_reply(client, chat_id, "<b>Use:</b> <code>/member मानव</code> या <code>/member Manav</code>", reply_to=msg_id, already_html=True)
            return True
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        matches = find_mentioned_members(arg, members, limit=1)
        if not matches:
            await send_reply(client, chat_id, f"<b>{html.escape(arg)}</b> अभी मेरी लिस्ट में नहीं है 😂 शायद चुपचाप बैठा है! एक बार मैसेज करेगा तो याद रख लूँगी।", reply_to=msg_id, already_html=True)
            return True
        m = matches[0]
        live_st = await check_live_status(client, chat_id, int(m["user_id"]))
        st = live_st or m.get("status") or "member"
        uname = f" (@{html.escape(m['username'])})" if m.get("username") else ""
        lines = [
            f"🕵️ <b>{html.escape(m.get('full_name') or 'Unknown')}</b>{uname}",
            f"• <b>Status:</b> <code>{html.escape(status_label(st))}</code>",
            f"• <b>Messages:</b> <code>{m.get('msg_count', 0)}</code>",
        ]
        if m.get("note"):
            lines.append(f"• <b>Note:</b> {html.escape(m['note'])}")
        rec = m.get("recent_msgs") or []
        if rec:
            lines.append("• <b>Recent chats:</b> " + " | ".join(html.escape(x[:60]) for x in rec[-3:]))
        await send_reply(client, chat_id, "\n".join(lines), reply_to=msg_id, already_html=True)
        return True

    if cmd == "/note":
        reply_user = (msg.get("reply_to_message") or {}).get("from")
        if reply_user and not reply_user.get("is_bot") and arg:
            await asyncio.to_thread(store.upsert_group_member, chat_id, reply_user, touch_seen=False)
            ok = await asyncio.to_thread(store.set_member_note, chat_id, int(reply_user["id"]), arg)
            if ok:
                await send_reply(client, chat_id, f"📝 याद कर लिया! <b>{html.escape(reply_user.get('first_name') or 'Member')}</b>: {html.escape(arg)}", reply_to=msg_id, already_html=True)
                return True
        parts = arg.split(maxsplit=1)
        if len(parts) < 2:
            await send_reply(client, chat_id, "<b>Use:</b>\n1. किसी के मैसेज पर रिप्लाई करके <code>/note कॉलेज स्टूडेंट है</code>\n2. या <code>/note मानव क्रिकेट खेलता है</code>", reply_to=msg_id, already_html=True)
            return True
        members = await asyncio.to_thread(store.get_group_members, chat_id)
        matches = find_mentioned_members(parts[0], members, limit=1)
        if not matches:
            await send_reply(client, chat_id, f"<b>{html.escape(parts[0])}</b> अभी याद की लिस्ट में नहीं है — उसके मैसेज पर रिप्लाई करके <code>/note</code> लिख दो!", reply_to=msg_id, already_html=True)
            return True
        m = matches[0]
        await asyncio.to_thread(store.set_member_note, chat_id, int(m["user_id"]), parts[1])
        await send_reply(client, chat_id, f"📝 पक्का याद रख लूँगी! <b>{html.escape(m.get('full_name') or 'Member')}</b>: {html.escape(parts[1])}", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/autoreply":
        if not await is_group_admin_or_owner(client, chat_id, sender_id):
            await send_reply(client, chat_id, "ये कमांड सिर्फ group admin या owner के लिए है 😉", reply_to=msg_id, already_html=True)
            return True
        val = arg.lower()
        if val == "on":
            await asyncio.to_thread(store.set_group_autoreply, chat_id, True)
            await send_reply(client, chat_id, "✅ ग्रुप Auto-Reply <b>ON</b> — मेंबर वाले मज़ेदार सवालों पर अपने आप जवाब दूँगी!", reply_to=msg_id, already_html=True)
        elif val == "off":
            await asyncio.to_thread(store.set_group_autoreply, chat_id, False)
            await send_reply(client, chat_id, "🔕 ग्रुप Auto-Reply <b>OFF</b> — अब सिर्फ reply / @mention / <code>/ask</code> पर जवाब।", reply_to=msg_id, already_html=True)
        else:
            st = "ON" if await asyncio.to_thread(store.get_group_autoreply, chat_id) else "OFF"
            await send_reply(client, chat_id, f"<b>Auto-Reply:</b> <code>{st}</code>\nUse: <code>/autoreply on</code> या <code>/autoreply off</code>", reply_to=msg_id, already_html=True)
        return True

    if cmd == "/forgetgroup":
        if not await is_group_admin_or_owner(client, chat_id, sender_id):
            await send_reply(client, chat_id, "ये कमांड सिर्फ group admin या owner के लिए है 😉", reply_to=msg_id, already_html=True)
            return True
        wipe_all = arg.strip().lower() == "all"
        await asyncio.to_thread(store.clear_group_memory, chat_id, wipe_all)
        if wipe_all:
            await send_reply(client, chat_id, "🧹 इस ग्रुप की चैट बातें और मेंबर लिस्ट दोनों क्लियर हो गईं!", reply_to=msg_id, already_html=True)
        else:
            await send_reply(client, chat_id, "🧹 इस ग्रुप की पुरानी चैट बातें साफ कर दीं (मेंबर नाम अभी भी याद हैं)!", reply_to=msg_id, already_html=True)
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
            left_user = msg["left_chat_member"]
            if not left_user.get("is_bot"):
                await asyncio.to_thread(store.set_group_member_status, chat_id, int(left_user.get("id", 0)), "left", left_user)

    sender = msg.get("from") or {}
    if not sender or sender.get("is_bot"):
        return

    user_id = int(sender.get("id", 0))
    first_name = sender.get("first_name") or "Jaan"
    sender_full = f"{sender.get('first_name') or ''} {sender.get('last_name') or ''}".strip() or first_name
    sender_uname = (sender.get("username") or "").strip().lstrip("@")
    text = (msg.get("text") or "").strip()

    is_cmd = text.startswith("/")
    cmd, arg = "", ""
    if is_cmd:
        parts = text.split(maxsplit=1)
        cmd = parts[0].split("@")[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

    if is_group:
        _track_task(sync_group_admins(client, chat_id))
        mem_text = text if (text and not is_cmd) else (None if text else _describe_non_text_for_memory(msg))
        await asyncio.to_thread(store.upsert_group_member, chat_id, sender, message_text=mem_text, touch_seen=True)
        if mem_text:
            await asyncio.to_thread(store.append_group_log, chat_id, user_id, sender_full, sender_uname, mem_text)

    if not text:
        if not is_group and is_allowed(user_id):
            await send_reply(client, chat_id, "अरे अभी मैं बस टेक्स्ट पढ़ पाती हूँ 😅 कुछ लिख के भेजो ना!", reply_to=msg_id, already_html=True)
        return

    if is_cmd and config.OWNER_ID and user_id == config.OWNER_ID:
        if await handle_owner_command(client, msg, chat_id, msg_id, cmd, arg):
            return

    if not is_allowed(user_id):
        if not is_group:
            locked = (
                f"🔒 <b>{html.escape(config.BOT_NAME)}</b>\n\n"
                f"ये बॉट अभी <b>private mode</b> में है।\n"
                f"• <b>Aapka User ID:</b> <code>{user_id}</code>"
            )
            await send_reply(client, chat_id, locked, reply_to=msg_id, already_html=True, reply_markup=owner_request_keyboard())
        return

    if is_group and is_cmd and cmd in {"/members", "/member", "/note", "/autoreply", "/forgetgroup"}:
        await handle_group_memory_command(client, msg, chat_id, msg_id, user_id, cmd, arg)
        return

    if is_cmd and cmd == "/start":
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        welcome = format_welcome_card(
            config.BOT_NAME, first_name, MOOD_LABELS[mood],
            emoji_map=store.get_emoji_map(), use_premium_emojis=config.USE_PREMIUM_EMOJIS,
        )
        await send_reply(client, chat_id, welcome, reply_to=msg_id, already_html=True, reply_markup=start_keyboard(mood))
        if not is_group:
            _track_task(send_log(client, f"✨ <b>New /start:</b> {html.escape(first_name)} (<code>{user_id}</code>)"))
        return

    if is_cmd and cmd == "/mood":
        mood = await asyncio.to_thread(store.get_mood, user_id, VALID_MOODS)
        await send_reply(
            client, chat_id,
            f"बताओ आज कौन सा मूड चाहिए? अभी: <b>{html.escape(MOOD_LABELS[mood])}</b> 😉",
            reply_to=msg_id, already_html=True, reply_markup=mood_only_keyboard(mood),
        )
        return

    if is_cmd and cmd == "/help":
        await send_reply(
            client, chat_id,
            "सीधा मैसेज भेजो या मस्ती करो! ग्रुप में सबके नाम और बातें याद रखती हूँ:\n"
            "• <code>/members</code> — याद रखे गए मेंबर्स की लिस्ट\n"
            "• <code>/member नाम</code> — लाइव स्टेटस और उसकी हाल की बातें\n"
            "• <code>/note नाम बात</code> — किसी मेंबर के बारे में फैक्ट सेव करो\n"
            "• <code>/autoreply on|off</code> — अपने-आप फनी जवाब चालू/बंद\n"
            "• <code>/mood</code> • <code>/reset</code> • <code>/start</code>",
            reply_to=msg_id, already_html=True,
        )
        return

    if is_cmd and cmd == "/reset":
        if is_group:
            await asyncio.to_thread(store.clear_group_memory, chat_id, False)
            await send_reply(client, chat_id, "ग्रुप की पुरानी चैट बातें क्लियर हो गईं 😉 मेंबर नाम अभी भी याद हैं!", reply_to=msg_id, already_html=True)
        else:
            await asyncio.to_thread(store.reset_history, user_id)
            await send_reply(client, chat_id, "चलो पुरानी बातें साइड रखते हैं 😉 अब एकदम फ्रेश स्टार्ट — बताओ क्या चल रहा है?", reply_to=msg_id, already_html=True)
        return

    prompt_text = text
    if is_group:
        members_cache = await asyncio.to_thread(store.get_group_members, chat_id)
        if cmd == "/ask":
            if not arg:
                await send_reply(client, chat_id, "पूछो ना, जैसे: <code>/ask मानव क्या करता है?</code>", reply_to=msg_id, already_html=True)
                return
            prompt_text = arg
        else:
            reply_sender_id = ((msg.get("reply_to_message") or {}).get("from") or {}).get("id")
            is_reply_to_me = bool(BOT_ID and reply_sender_id == BOT_ID)
            mentioned = bool(BOT_USERNAME and f"@{BOT_USERNAME.lower()}" in text.lower())
            auto_ok = (
                await asyncio.to_thread(store.get_group_autoreply, chat_id)
                and not is_cmd
                and should_auto_reply_in_group(text, members_cache)
            )
            if not (is_reply_to_me or mentioned or auto_ok):
                return
            if mentioned:
                prompt_text = re.sub(rf"@{re.escape(BOT_USERNAME)}", "", text, flags=re.IGNORECASE).strip()
            prompt_text = prompt_text or "Hi!"
    elif is_cmd and cmd == "/ask":
        prompt_text = arg or "Hi!"
    elif is_cmd:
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

            group_ctx = build_group_context_block(
                chat_title=chat_title,
                sender_name=sender_full,
                members=members,
                group_log=group_log,
                mentioned_members=mentioned_members,
                live_statuses=live_statuses,
                max_directory=config.MAX_GROUP_MEMBERS_IN_CONTEXT,
            )
            speaker_tag = f"{sender_full}" + (f" (@{sender_uname})" if sender_uname else "")
            reply = await ask_gemini(
                client, user_id, f"[{speaker_tag}]: {prompt_text}", mood,
                history=[], is_group=True, group_context=group_ctx,
            )
            await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False, reply_markup=None)
            await asyncio.to_thread(store.append_group_log, chat_id, BOT_ID or 0, "GF Bot", BOT_USERNAME, reply)
        else:
            history = await asyncio.to_thread(store.get_history, user_id)
            reply = await ask_gemini(client, user_id, prompt_text, mood, history)
            await send_reply(client, chat_id, reply, reply_to=msg_id, already_html=False, reply_markup=None)
            await asyncio.to_thread(store.save_message, user_id, "user", prompt_text)
            await asyncio.to_thread(store.save_message, user_id, "model", reply)


async def polling_loop(api_client: httpx.AsyncClient) -> None:
    global BOT_ID, BOT_USERNAME
    if not config.BOT_TOKEN:
        log.error("BOT_TOKEN missing — web server up, polling skipped.")
        return

    me = await tg_call(api_client, "getMe", {})
    if me.get("ok"):
        BOT_ID = me["result"]["id"]
        BOT_USERNAME = me["result"].get("username", "")
        log.info("Bot online as @%s (%s) | storage=%s", BOT_USERNAME, BOT_ID, store.mode)
        _track_task(
            send_log(
                api_client,
                f"🚀 <b>{html.escape(config.BOT_NAME)} v3 Online</b>\n"
                f"• Bot: @{html.escape(BOT_USERNAME)}\n"
                f"• Storage: <code>{html.escape(store.mode)}</code>",
            )
        )
    await tg_call(api_client, "deleteWebhook", {"drop_pending_updates": True})

    async with httpx.AsyncClient(timeout=45.0) as poll_client:
        offset = 0
        while True:
            try:
                resp = await poll_client.get(
                    f"{config.TG_API_BASE}/getUpdates",
                    params={
                        "offset": offset,
                        "timeout": 25,
                        "allowed_updates": ["message", "callback_query", "chat_member", "my_chat_member"],
                    },
                )
                data = resp.json()
                if not data.get("ok"):
                    if data.get("error_code") == 409:
                        log.warning("409 Conflict: stop any second running instance with this BOT_TOKEN.")
                    await asyncio.sleep(3)
                    continue

                for upd in data.get("result", []):
                    upd_id = upd["update_id"]
                    offset = upd_id + 1
                    if not _mark_update_seen(upd_id):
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
                log.info("Polling stopped cleanly.")
                break
            except Exception as exc:
                log.warning("Polling error: %s", exc)
                await asyncio.sleep(2.5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    limits = httpx.Limits(max_keepalive_connections=20, max_connections=50)
    async with httpx.AsyncClient(limits=limits) as api_client:
        poll_task = asyncio.create_task(polling_loop(api_client))
        try:
            yield
        finally:
            poll_task.cancel()
            try:
                await poll_task
            except asyncio.CancelledError:
                pass
            if _active_tasks:
                await asyncio.gather(*list(_active_tasks), return_exceptions=True)
            store.close()


app = FastAPI(title=config.BOT_NAME, lifespan=lifespan)


@app.get("/")
async def health():
    return {
        "status": "ok",
        "version": "3.0",
        "bot": BOT_USERNAME or "starting",
        "storage": store.mode,
        "public_mode": store.get_public_mode(),
        "premium_emojis_configured": len(store.get_emoji_map()),
        "hub_url": f"{config.PUBLIC_URL}/hub" if config.PUBLIC_URL.startswith("https://") else None,
    }


@app.get("/hub", response_class=HTMLResponse)
async def html_hub():
    return HTMLResponse(content=render_hub_html(BOT_USERNAME))
