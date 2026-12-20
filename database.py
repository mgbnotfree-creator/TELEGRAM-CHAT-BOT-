"""MongoDB Atlas + fast write-through RAM cache for MGB GF Chatbot v4.

Persists:
  - Authorized users, moods & DM chat history
  - Global settings (public_mode, custom_emojis, stickers, last_backup_ts)
  - Group member profiles (names, @username, status, recent_msgs, manual note,
    auto-learned facts, birthday DD-MM, daily streak & message counts)
  - Group rolling chat logs & per-group settings (auto_reply, reactions, idle timestamps)
"""

import logging
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Dict, List, Optional, Set, Tuple

import config
from group_memory import now_tz

log = logging.getLogger("mgb_gf_bot.db")

try:
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError
except ImportError:  # pragma: no cover
    MongoClient = None
    PyMongoError = Exception

try:
    import certifi
except ImportError:  # pragma: no cover
    certifi = None


def _build_full_name(user: dict) -> Tuple[str, str]:
    first = (user.get("first_name") or "").strip()
    last = (user.get("last_name") or "").strip()
    full = f"{first} {last}".strip() or (user.get("username") or "").strip() or f"User {user.get('id', '')}"
    return first or full, full


def _today_key() -> str:
    return now_tz(config.TIMEZONE_OFFSET_MIN).strftime("%Y-%m-%d")


def _yesterday_key() -> str:
    return (now_tz(config.TIMEZONE_OFFSET_MIN) - timedelta(days=1)).strftime("%Y-%m-%d")


class BotStore:
    """Fast persistent store with zero-latency RAM caching and safe fallback."""

    def __init__(self):
        self.max_history = config.MAX_HISTORY
        self.max_group_log = config.MAX_GROUP_LOG
        self.max_group_member_msgs = config.MAX_GROUP_MEMBER_MSGS
        self.default_group_auto_reply = config.GROUP_AUTO_REPLY_DEFAULT

        self._client = None
        self._users = None
        self._history = None
        self._settings = None
        self._group_members = None
        self._group_logs = None
        self._group_settings = None

        self._ram_history: Dict[int, deque] = defaultdict(lambda: deque(maxlen=self.max_history))
        self._history_loaded: Set[int] = set()
        self._ram_moods: Dict[int, str] = {}
        self._ram_auth: Dict[int, bool] = {}
        self._ram_public: bool = config.PUBLIC_MODE_DEFAULT
        self._ram_emojis: Dict[str, str] = dict(config.PREMIUM_EMOJI_MAP or {})
        self._ram_stickers: Dict[str, str] = dict(config.STICKER_MAP or {})
        self._last_backup_ts: float = 0.0

        self._ram_group_members: Dict[int, Dict[int, dict]] = {}
        self._group_members_loaded: Set[int] = set()
        self._ram_group_logs: Dict[int, deque] = defaultdict(lambda: deque(maxlen=self.max_group_log))
        self._group_logs_loaded: Set[int] = set()
        self._ram_group_settings: Dict[int, dict] = {}
        self._group_settings_loaded: bool = False
        self._admin_sync_ts: Dict[int, float] = {}

        self.mode = "RAM (Memory)"

        if config.MONGO_URI and MongoClient is not None:
            try:
                kwargs = {"serverSelectionTimeoutMS": 5000}
                if certifi is not None:
                    kwargs["tlsCAFile"] = certifi.where()
                self._client = MongoClient(config.MONGO_URI, **kwargs)
                self._client.admin.command("ping")
                db = self._client["mgb_gf_bot"]
                self._users = db["users"]
                self._history = db["history"]
                self._settings = db["settings"]
                self._group_members = db["group_members"]
                self._group_logs = db["group_logs"]
                self._group_settings = db["group_settings"]
                self._users.create_index("user_id", unique=True)
                self._history.create_index([("user_id", 1), ("ts", 1)])
                self._group_members.create_index([("chat_id", 1), ("user_id", 1)], unique=True)
                self._group_logs.create_index([("chat_id", 1), ("ts", 1)])
                self._group_settings.create_index("chat_id", unique=True)
                self.mode = "MongoDB + Cache"
                self._preload_global_settings()
                self._preload_group_settings()
                log.info("MongoDB connected with v4 write-through RAM cache.")
            except Exception as exc:
                log.warning("MongoDB unavailable, using RAM fallback: %s", exc)
                self._client = None
                self._users = None
                self._history = None
                self._settings = None
                self._group_members = None
                self._group_logs = None
                self._group_settings = None

    def _preload_global_settings(self) -> None:
        if self._settings is None:
            return
        try:
            doc = self._settings.find_one({"_id": "global"})
            if not doc:
                return
            if "public_mode" in doc:
                self._ram_public = bool(doc["public_mode"])
            if "last_backup_ts" in doc:
                self._last_backup_ts = float(doc["last_backup_ts"] or 0.0)
            saved_emojis = doc.get("custom_emojis")
            if isinstance(saved_emojis, dict):
                for k, v in saved_emojis.items():
                    if isinstance(k, str) and isinstance(v, str):
                        self._ram_emojis[k] = v
            saved_stickers = doc.get("stickers")
            if isinstance(saved_stickers, dict):
                for k, v in saved_stickers.items():
                    if isinstance(k, str) and isinstance(v, str):
                        self._ram_stickers[k] = v
        except PyMongoError as exc:
            log.warning("Failed preloading global settings: %s", exc)

    def _preload_group_settings(self) -> None:
        if self._group_settings is None:
            return
        try:
            for doc in self._group_settings.find({}, {"_id": 0}):
                cid = int(doc.get("chat_id", 0))
                if cid:
                    self._ram_group_settings[cid] = doc
            self._group_settings_loaded = True
        except PyMongoError as exc:
            log.warning("Failed preloading group settings: %s", exc)

    # --- Global Settings ---
    def get_public_mode(self) -> bool:
        return self._ram_public

    def set_public_mode(self, enabled: bool) -> None:
        self._ram_public = bool(enabled)
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"public_mode": self._ram_public, "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_public_mode error: %s", exc)

    def get_last_backup_ts(self) -> float:
        return self._last_backup_ts

    def set_last_backup_ts(self, ts: float) -> None:
        self._last_backup_ts = float(ts)
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"last_backup_ts": self._last_backup_ts}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_last_backup_ts error: %s", exc)

    # --- Custom Premium Emojis (replace full dict safely — avoids dot/dollar Mongo keys!) ---
    def get_emoji_map(self) -> Dict[str, str]:
        return dict(self._ram_emojis)

    def set_custom_emoji(self, emoji: str, emoji_id: str) -> None:
        self._ram_emojis[emoji] = emoji_id
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"custom_emojis": dict(self._ram_emojis), "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_custom_emoji error: %s", exc)

    def remove_custom_emoji(self, emoji: str) -> bool:
        if emoji == "all":
            self._ram_emojis.clear()
            existed = True
        else:
            existed = emoji in self._ram_emojis
            self._ram_emojis.pop(emoji, None)
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"custom_emojis": dict(self._ram_emojis), "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("remove_custom_emoji error: %s", exc)
        return existed

    # --- Stickers ---
    def get_stickers(self) -> Dict[str, str]:
        return dict(self._ram_stickers)

    def set_sticker(self, mood: str, file_id: str) -> None:
        self._ram_stickers[mood.lower().strip()] = file_id.strip()
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"stickers": dict(self._ram_stickers), "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_sticker error: %s", exc)

    def remove_sticker(self, mood: str) -> bool:
        key = mood.lower().strip()
        if key == "all":
            self._ram_stickers.clear()
            existed = True
        else:
            existed = key in self._ram_stickers
            self._ram_stickers.pop(key, None)
        if self._settings is not None:
            try:
                self._settings.update_one(
                    {"_id": "global"},
                    {"$set": {"stickers": dict(self._ram_stickers), "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("remove_sticker error: %s", exc)
        return existed

    # --- Auth & Mood ---
    def is_auth(self, user_id: int) -> bool:
        if user_id in self._ram_auth:
            return self._ram_auth[user_id]
        allowed = False
        if self._users is not None:
            try:
                doc = self._users.find_one({"user_id": user_id}, {"auth": 1})
                allowed = bool(doc and doc.get("auth"))
            except PyMongoError as exc:
                log.warning("is_auth error: %s", exc)
        self._ram_auth[user_id] = allowed
        return allowed

    def set_auth(self, user_id: int, status: bool) -> None:
        self._ram_auth[user_id] = bool(status)
        if self._users is not None:
            try:
                self._users.update_one(
                    {"user_id": user_id},
                    {"$set": {"auth": bool(status), "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_auth error: %s", exc)

    def get_mood(self, user_id: int, valid_moods: Tuple[str, ...]) -> str:
        cached = self._ram_moods.get(user_id)
        if cached in valid_moods:
            return cached
        chosen = valid_moods[0]
        if self._users is not None:
            try:
                doc = self._users.find_one({"user_id": user_id}, {"mood": 1})
                mood = doc.get("mood") if doc else None
                if mood in valid_moods:
                    chosen = mood
            except PyMongoError as exc:
                log.warning("get_mood error: %s", exc)
        self._ram_moods[user_id] = chosen
        return chosen

    def set_mood(self, user_id: int, mood: str, valid_moods: Tuple[str, ...]) -> str:
        chosen = mood if mood in valid_moods else valid_moods[0]
        self._ram_moods[user_id] = chosen
        if self._users is not None:
            try:
                self._users.update_one(
                    {"user_id": user_id},
                    {"$set": {"mood": chosen, "updated_at": time.time()}},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("set_mood error: %s", exc)
        return chosen

    # --- DM History ---
    def get_history(self, user_id: int) -> List[dict]:
        if user_id not in self._history_loaded:
            self._history_loaded.add(user_id)
            if self._history is not None:
                try:
                    docs = list(
                        self._history.find({"user_id": user_id}, {"role": 1, "text": 1, "_id": 0})
                        .sort("ts", -1)
                        .limit(self.max_history)
                    )
                    docs.reverse()
                    for d in docs:
                        self._ram_history[user_id].append(d)
                except PyMongoError as exc:
                    log.warning("get_history load error: %s", exc)
        return list(self._ram_history[user_id])

    def save_message(self, user_id: int, role: str, text: str) -> None:
        clipped = (text or "").strip()[:3000]
        if not clipped:
            return
        self._history_loaded.add(user_id)
        self._ram_history[user_id].append({"role": role, "text": clipped})
        if self._history is not None:
            try:
                self._history.insert_one(
                    {"user_id": user_id, "role": role, "text": clipped, "ts": time.time()}
                )
                count = self._history.count_documents({"user_id": user_id})
                if count > self.max_history * 2:
                    old = list(
                        self._history.find({"user_id": user_id}, {"_id": 1})
                        .sort("ts", 1)
                        .limit(count - self.max_history)
                    )
                    if old:
                        self._history.delete_many({"_id": {"$in": [d["_id"] for d in old]}})
            except PyMongoError as exc:
                log.warning("save_message error: %s", exc)

    def reset_history(self, user_id: int) -> None:
        self._history_loaded.add(user_id)
        self._ram_history[user_id].clear()
        if self._history is not None:
            try:
                self._history.delete_many({"user_id": user_id})
            except PyMongoError as exc:
                log.warning("reset_history error: %s", exc)

    # --- Group Settings Registry ---
    def _ensure_group_setting(self, chat_id: int, title: str = "") -> dict:
        doc = self._ram_group_settings.get(chat_id)
        if doc is None:
            if self._group_settings is not None:
                try:
                    found = self._group_settings.find_one({"chat_id": chat_id}, {"_id": 0})
                    if found:
                        doc = found
                except PyMongoError:
                    pass
            if doc is None:
                doc = {
                    "chat_id": chat_id,
                    "title": title or f"Group {chat_id}",
                    "auto_reply": self.default_group_auto_reply,
                    "reactions": config.ENABLE_AUTO_REACTIONS,
                    "last_active_ts": 0.0,
                    "last_idle_checkin_ts": 0.0,
                }
            self._ram_group_settings[chat_id] = doc
        if title:
            doc["title"] = title
        return doc

    def _save_group_setting(self, chat_id: int, doc: dict) -> None:
        self._ram_group_settings[chat_id] = doc
        if self._group_settings is not None:
            try:
                self._group_settings.update_one(
                    {"chat_id": chat_id},
                    {"$set": dict(doc)},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("save_group_setting error: %s", exc)

    def touch_group_activity(self, chat_id: int, title: str = "") -> None:
        doc = self._ensure_group_setting(chat_id, title)
        doc["last_active_ts"] = time.time()
        self._save_group_setting(chat_id, doc)

    def mark_group_idle_checkin(self, chat_id: int) -> None:
        doc = self._ensure_group_setting(chat_id)
        doc["last_idle_checkin_ts"] = time.time()
        self._save_group_setting(chat_id, doc)

    def get_group_autoreply(self, chat_id: int) -> bool:
        return bool(self._ensure_group_setting(chat_id).get("auto_reply", self.default_group_auto_reply))

    def set_group_autoreply(self, chat_id: int, enabled: bool) -> None:
        doc = self._ensure_group_setting(chat_id)
        doc["auto_reply"] = bool(enabled)
        self._save_group_setting(chat_id, doc)

    def get_group_reactions(self, chat_id: int) -> bool:
        return bool(self._ensure_group_setting(chat_id).get("reactions", config.ENABLE_AUTO_REACTIONS))

    def set_group_reactions(self, chat_id: int, enabled: bool) -> None:
        doc = self._ensure_group_setting(chat_id)
        doc["reactions"] = bool(enabled)
        self._save_group_setting(chat_id, doc)

    def list_known_groups(self) -> List[dict]:
        cids = set(self._ram_group_settings.keys()) | set(self._ram_group_members.keys())
        out = []
        for cid in sorted(cids):
            doc = dict(self._ensure_group_setting(cid))
            doc["member_count"] = len(self.get_group_members(cid))
            out.append(doc)
        return out

    # --- Group Member Memory (Profiles + Facts + Birthdays + Streaks) ---
    def _ensure_group_members_loaded(self, chat_id: int) -> Dict[int, dict]:
        if chat_id not in self._group_members_loaded:
            self._group_members_loaded.add(chat_id)
            bucket = self._ram_group_members.setdefault(chat_id, {})
            if self._group_members is not None:
                try:
                    for doc in self._group_members.find({"chat_id": chat_id}, {"_id": 0}):
                        uid = int(doc.get("user_id", 0))
                        if uid:
                            bucket[uid] = doc
                except PyMongoError as exc:
                    log.warning("group_members load error: %s", exc)
        return self._ram_group_members.setdefault(chat_id, {})

    def _save_member_doc(self, chat_id: int, uid: int, doc: dict) -> None:
        self._ensure_group_members_loaded(chat_id)[uid] = doc
        if self._group_members is not None:
            try:
                self._group_members.update_one(
                    {"chat_id": chat_id, "user_id": uid},
                    {"$set": dict(doc)},
                    upsert=True,
                )
            except PyMongoError as exc:
                log.warning("save_member_doc error: %s", exc)

    def upsert_group_member(
        self,
        chat_id: int,
        user: dict,
        explicit_status: Optional[str] = None,
        message_text: Optional[str] = None,
        touch_seen: bool = True,
    ) -> Optional[dict]:
        if not user or user.get("is_bot"):
            return None
        uid = int(user.get("id") or 0)
        if not uid:
            return None

        bucket = self._ensure_group_members_loaded(chat_id)
        existing = bucket.get(uid) or {
            "chat_id": chat_id,
            "user_id": uid,
            "status": "member",
            "msg_count": 0,
            "daily_msgs": 0,
            "last_msg_day": "",
            "streak_days": 0,
            "recent_msgs": [],
            "note": "",
            "facts": [],
            "birthday": "",
            "last_bday_wish_year": 0,
            "last_seen": 0.0,
        }

        first_name, full_name = _build_full_name(user)
        existing["first_name"] = first_name
        existing["full_name"] = full_name
        existing["username"] = (user.get("username") or "").strip().lstrip("@")

        if explicit_status:
            existing["status"] = explicit_status
        elif existing.get("status") in {"left", "kicked"} and message_text is not None:
            existing["status"] = "member"
        elif not existing.get("status"):
            existing["status"] = "member"

        now = time.time()
        if touch_seen or not existing.get("last_seen"):
            existing["last_seen"] = now

        if message_text is not None:
            clean_msg = message_text.strip()[:260]
            if clean_msg:
                existing["msg_count"] = int(existing.get("msg_count", 0)) + 1
                today = _today_key()
                prev_day = existing.get("last_msg_day") or ""
                if prev_day == today:
                    existing["daily_msgs"] = int(existing.get("daily_msgs", 0)) + 1
                else:
                    existing["daily_msgs"] = 1
                    existing["streak_days"] = (
                        int(existing.get("streak_days", 0)) + 1 if prev_day == _yesterday_key() else 1
                    )
                    existing["last_msg_day"] = today
                rec = list(existing.get("recent_msgs") or [])
                rec.append(clean_msg)
                existing["recent_msgs"] = rec[-self.max_group_member_msgs:]

        self._save_member_doc(chat_id, uid, existing)
        return dict(existing)

    def set_group_member_status(
        self,
        chat_id: int,
        user_id: int,
        status: str,
        user: Optional[dict] = None,
    ) -> None:
        if user and not user.get("is_bot"):
            self.upsert_group_member(chat_id, user, explicit_status=status, touch_seen=(status not in {"left", "kicked"}))
            return
        bucket = self._ensure_group_members_loaded(chat_id)
        if user_id in bucket:
            bucket[user_id]["status"] = status
            self._save_member_doc(chat_id, user_id, bucket[user_id])

    def set_member_note(self, chat_id: int, user_id: int, note: str) -> bool:
        bucket = self._ensure_group_members_loaded(chat_id)
        if user_id not in bucket:
            return False
        bucket[user_id]["note"] = (note or "").strip()[:240]
        self._save_member_doc(chat_id, user_id, bucket[user_id])
        return True

    def add_member_fact(self, chat_id: int, user_id: int, fact: str) -> bool:
        bucket = self._ensure_group_members_loaded(chat_id)
        if user_id not in bucket:
            return False
        clean = (fact or "").strip()[:120]
        if not clean:
            return False
        facts = list(bucket[user_id].get("facts") or [])
        lowered = {f.lower() for f in facts}
        if clean.lower() in lowered:
            return False
        facts.append(clean)
        bucket[user_id]["facts"] = facts[-10:]
        self._save_member_doc(chat_id, user_id, bucket[user_id])
        return True

    def set_member_birthday(self, chat_id: int, user_id: int, bday_dd_mm: str) -> bool:
        bucket = self._ensure_group_members_loaded(chat_id)
        if user_id not in bucket:
            return False
        bucket[user_id]["birthday"] = bday_dd_mm
        self._save_member_doc(chat_id, user_id, bucket[user_id])
        return True

    def mark_birthday_wished(self, chat_id: int, user_id: int, year: int) -> None:
        bucket = self._ensure_group_members_loaded(chat_id)
        if user_id in bucket:
            bucket[user_id]["last_bday_wish_year"] = int(year)
            self._save_member_doc(chat_id, user_id, bucket[user_id])

    def get_group_members(self, chat_id: int) -> List[dict]:
        bucket = self._ensure_group_members_loaded(chat_id)
        return sorted(bucket.values(), key=lambda m: float(m.get("last_seen", 0)), reverse=True)

    # --- Group Rolling Chat Log ---
    def _ensure_group_log_loaded(self, chat_id: int) -> deque:
        if chat_id not in self._group_logs_loaded:
            self._group_logs_loaded.add(chat_id)
            dq = self._ram_group_logs[chat_id]
            if self._group_logs is not None:
                try:
                    docs = list(
                        self._group_logs.find({"chat_id": chat_id}, {"_id": 0})
                        .sort("ts", -1)
                        .limit(self.max_group_log)
                    )
                    docs.reverse()
                    for d in docs:
                        dq.append(d)
                except PyMongoError as exc:
                    log.warning("group_logs load error: %s", exc)
        return self._ram_group_logs[chat_id]

    def append_group_log(
        self,
        chat_id: int,
        user_id: int,
        display_name: str,
        username: str,
        text: str,
    ) -> None:
        clean = (text or "").strip()[:280]
        if not clean:
            return
        entry = {
            "chat_id": chat_id,
            "user_id": user_id,
            "name": (display_name or "Member")[:50],
            "username": (username or "").lstrip("@")[:40],
            "text": clean,
            "ts": time.time(),
        }
        dq = self._ensure_group_log_loaded(chat_id)
        dq.append(entry)
        if self._group_logs is not None:
            try:
                self._group_logs.insert_one(dict(entry))
                count = self._group_logs.count_documents({"chat_id": chat_id})
                if count > self.max_group_log * 2:
                    old = list(
                        self._group_logs.find({"chat_id": chat_id}, {"_id": 1})
                        .sort("ts", 1)
                        .limit(count - self.max_group_log)
                    )
                    if old:
                        self._group_logs.delete_many({"_id": {"$in": [d["_id"] for d in old]}})
            except PyMongoError as exc:
                log.warning("append_group_log error: %s", exc)

    def get_group_log(self, chat_id: int) -> List[dict]:
        return list(self._ensure_group_log_loaded(chat_id))

    def clear_group_memory(self, chat_id: int, wipe_members: bool = False) -> None:
        self._group_logs_loaded.add(chat_id)
        self._ram_group_logs[chat_id].clear()
        if self._group_logs is not None:
            try:
                self._group_logs.delete_many({"chat_id": chat_id})
            except PyMongoError as exc:
                log.warning("clear_group_memory logs error: %s", exc)
        if wipe_members:
            self._group_members_loaded.add(chat_id)
            self._ram_group_members[chat_id] = {}
            self._admin_sync_ts.pop(chat_id, None)
            if self._group_members is not None:
                try:
                    self._group_members.delete_many({"chat_id": chat_id})
                except PyMongoError as exc:
                    log.warning("clear_group_memory members error: %s", exc)

    def should_sync_admins(self, chat_id: int, interval_sec: int = 1800) -> bool:
        return (time.time() - self._admin_sync_ts.get(chat_id, 0.0)) >= interval_sec

    def mark_admins_synced(self, chat_id: int) -> None:
        self._admin_sync_ts[chat_id] = time.time()

    # --- Safe Backup Snapshot (never includes API keys or tokens!) ---
    def export_backup_dict(self) -> dict:
        groups_out = {}
        cids = set(self._ram_group_settings.keys()) | set(self._ram_group_members.keys())
        if self._group_members is not None:
            try:
                cids |= {int(c) for c in self._group_members.distinct("chat_id") if c}
            except PyMongoError:
                pass
        for cid in sorted(cids):
            groups_out[str(cid)] = {
                "settings": dict(self._ensure_group_setting(cid)),
                "members": self.get_group_members(cid),
            }
        return {
            "exported_at_ist": now_tz(config.TIMEZONE_OFFSET_MIN).isoformat(),
            "storage_mode": self.mode,
            "public_mode": self._ram_public,
            "custom_emojis": dict(self._ram_emojis),
            "stickers": dict(self._ram_stickers),
            "groups": groups_out,
        }

    def stats(self) -> Tuple[str, int, int, int, int, int]:
        if self._users is not None and self._history is not None:
            try:
                gm_count = self._group_members.count_documents({}) if self._group_members is not None else 0
                return (
                    self.mode,
                    self._users.count_documents({"auth": True}),
                    self._history.count_documents({}),
                    len(self._ram_emojis),
                    gm_count,
                    len(self._ram_stickers),
                )
            except PyMongoError as exc:
                log.warning("stats error: %s", exc)
        auth_count = sum(1 for v in self._ram_auth.values() if v)
        total_msgs = sum(len(v) for v in self._ram_history.values())
        gm_count = sum(len(b) for b in self._ram_group_members.values())
        return ("RAM (Fallback)", auth_count, total_msgs, len(self._ram_emojis), gm_count, len(self._ram_stickers))

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:
                pass


store = BotStore()
