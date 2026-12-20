"""Lightweight IST-aware scheduler for birthdays, idle check-ins, and JSON backups."""

import asyncio
import html
import json
import logging
import time
from typing import Callable

import httpx

import config
from ai_client import ai_router
from database import store
from group_memory import is_active_status, now_tz

log = logging.getLogger("mgb_gf_bot.scheduler")


async def send_json_backup(
    client: httpx.AsyncClient,
    target_chat_id: int,
    caption: str = "",
) -> bool:
    """Export safe MongoDB/RAM snapshot (no API keys!) as a Telegram JSON document."""
    if not target_chat_id or not config.TG_API_BASE:
        return False
    snap = await asyncio.to_thread(store.export_backup_dict)
    raw = json.dumps(snap, ensure_ascii=False, indent=2).encode("utf-8")
    stamp = now_tz(config.TIMEZONE_OFFSET_MIN).strftime("%Y%m%d_%H%M")
    filename = f"mgb_gf_backup_{stamp}.json"
    cap = caption or (
        f"💾 <b>Auto Backup</b> ({html.escape(stamp)} IST)\n"
        f"• Storage: <code>{html.escape(snap.get('storage_mode', ''))}</code>\n"
        f"• Groups: <code>{len(snap.get('groups', {}))}</code>"
    )
    try:
        resp = await client.post(
            f"{config.TG_API_BASE}/sendDocument",
            data={"chat_id": str(target_chat_id), "caption": cap, "parse_mode": "HTML"},
            files={"document": (filename, raw, "application/json")},
            timeout=30.0,
        )
        ok = bool(resp.json().get("ok"))
        if ok:
            await asyncio.to_thread(store.set_last_backup_ts, time.time())
        else:
            log.warning("Backup sendDocument failed: %s", resp.text[:200])
        return ok
    except Exception as exc:
        log.warning("Backup upload error: %s", exc)
        return False


async def run_scheduler_loop(client: httpx.AsyncClient, send_reply_fn: Callable) -> None:
    """Run gentle periodic checks every 10 minutes (safe on Render)."""
    await asyncio.sleep(25)
    while True:
        try:
            now_dt = now_tz(config.TIMEZONE_OFFSET_MIN)
            today_dd_mm = now_dt.strftime("%d-%m")
            now_ts = time.time()

            # 1. Birthday Wishes (IST)
            if config.ENABLE_BIRTHDAY_WISHES:
                for grp in store.list_known_groups():
                    cid = int(grp["chat_id"])
                    if cid >= 0:
                        continue
                    for m in store.get_group_members(cid):
                        if not is_active_status(m.get("status", "member")):
                            continue
                        if m.get("birthday") != today_dd_mm:
                            continue
                        if int(m.get("last_bday_wish_year", 0)) >= now_dt.year:
                            continue
                        name = m.get("full_name") or "Friend"
                        wish, _ = await ai_router.generate_text(
                            client,
                            user_id=0,
                            user_text=f"Write a short, warm, funny 2-line birthday wish in Hindi/Hinglish for group member {name}!",
                            mood="masti",
                            history=[],
                            is_group=True,
                        )
                        mention = f'<a href="tg://user?id={m["user_id"]}">{html.escape(name)}</a>'
                        await send_reply_fn(
                            client, cid,
                            f"🎂🎉 <b>Happy Birthday {mention}!</b>\n{html.escape(wish)}",
                            already_html=True,
                        )
                        await asyncio.to_thread(store.mark_birthday_wished, cid, int(m["user_id"]), now_dt.year)

            # 2. Idle Group Icebreaker (only daytime 9 AM - 10 PM IST, zero night spam)
            if config.ENABLE_IDLE_CHECKIN and 9 <= now_dt.hour <= 22:
                idle_sec = config.IDLE_CHECKIN_HOURS * 3600
                for grp in store.list_known_groups():
                    cid = int(grp["chat_id"])
                    if cid >= 0:
                        continue
                    last_act = float(grp.get("last_active_ts") or 0.0)
                    last_chk = float(grp.get("last_idle_checkin_ts") or 0.0)
                    if last_act > 0 and (now_ts - last_act) >= idle_sec and last_chk < last_act:
                        ice, _ = await ai_router.generate_text(
                            client,
                            user_id=0,
                            user_text="The Telegram group has been quiet for many hours. Write ONE playful, funny 1-line Hindi/Hinglish check-in message!",
                            mood="masti",
                            history=[],
                            is_group=True,
                        )
                        await send_reply_fn(client, cid, ice, already_html=False)
                        await asyncio.to_thread(store.mark_group_idle_checkin, cid)

            # 3. Auto JSON Backup to LOGGER_ID
            if config.ENABLE_AUTO_BACKUP and config.LOGGER_ID:
                interval_sec = config.BACKUP_INTERVAL_HOURS * 3600
                if (now_ts - store.get_last_backup_ts()) >= interval_sec:
                    await send_json_backup(client, config.LOGGER_ID)

        except asyncio.CancelledError:
            log.info("Scheduler stopped cleanly.")
            break
        except Exception as exc:
            log.warning("Scheduler tick error: %s", exc)

        await asyncio.sleep(600)
