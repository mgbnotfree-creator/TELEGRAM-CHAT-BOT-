"""Smart group member memory: Hindi/English matching, auto-facts, birthdays & titles."""

import re
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

_DEV_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "ऑ": "o", "ऍ": "e",
}
_DEV_MATRAS = {
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
    "ॉ": "o", "ॅ": "e",
}
_DEV_CONSONANTS = {
    "क": "k", "क़": "k", "ख": "kh", "ख़": "kh", "ग": "g", "ग़": "g",
    "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "ज़": "z",
    "झ": "jh", "ञ": "n", "ट": "t", "ठ": "th", "ड": "d", "ड़": "r",
    "ढ": "dh", "ढ़": "rh", "ण": "n", "त": "t", "थ": "th", "द": "d",
    "ध": "dh", "न": "n", "प": "p", "फ": "f", "फ़": "f", "ब": "b",
    "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l",
    "व": "v", "श": "s", "ष": "s", "स": "s", "ह": "h",
}
_DEV_NASALS = {"ं": "n", "ँ": "n", "ः": "h"}
_VIRAMA = "्"
_NUKTA = "़"

_STOP_WORDS = {
    "kya", "hai", "hain", "nhi", "nahi", "nahin", "ya", "aur", "ka", "ki", "ke",
    "ko", "se", "me", "mein", "par", "pe", "bhai", "yaar", "bro", "broo", "bot",
    "babu", "baby", "jaan", "janu", "gf", "grp", "group", "karta", "karti", "karte",
    "krta", "krti", "krte", "kon", "kaun", "kaha", "kahan", "gaya", "gayi", "gaye",
    "hoga", "hogi", "honge", "tha", "thi", "the", "wo", "woh", "ye", "yeh", "sab",
    "log", "bata", "batao", "bol", "bolo", "bola", "boli", "aaj", "kal", "abhi",
    "acha", "accha", "theek", "thik", "ok", "hi", "hello", "hey", "hii", "hlo",
    "good", "morning", "night", "how", "are", "you", "what", "who", "where",
    "does", "doing", "left", "join", "joined", "member", "admin", "owner",
    "still", "here", "there", "this", "that", "from", "with", "about", "info",
    "tell", "please", "pls", "plz", "kar", "karo", "rahi", "raha", "rahe",
    "hota", "hoti", "hote", "kaise", "kaisa", "kaisi", "kyu", "kyun", "kab",
    "kitna", "kitne", "naam", "name", "id", "mere", "meri", "tera", "teri",
    "unka", "unki", "iska", "iski", "sath", "saath", "bhi", "toh", "to", "na",
    "ji", "arre", "arey", "oy", "oye", "sun", "suno", "dekh", "dekho",
}

_PRESENCE_RE = re.compile(
    r"(ग्रुप\s*में\s*है|ग्रुप\s*मे\s*है|है\s*या\s*नहीं|है\s*क्या|निकल\s*गया|छोड़\s*दिया|"
    r"चला\s*गया|गायब|कहाँ\s*है|कहा\s*है|आया\s*क्या|लेफ्ट|group\s*m(?:ein|e)\s*h|"
    r"hai\s*ya\s*nahi|hai\s*ya\s*nhi|still\s+in\s+(?:the\s+)?group|in\s+(?:the\s+)?group|"
    r"left\s+(?:the\s+)?group|\bleft\b|\bkicked\b|\bbanned\b|\bremoved\b|"
    r"kaha\s*gaya|kahan\s*gaya|kaha\s*h\b|kahan\s*hai|nikal\s*gaya)",
    re.IGNORECASE,
)

_INFO_RE = re.compile(
    r"(क्या\s*करता|क्या\s*करती|क्या\s*करते|क्या\s*काम|कौन\s*है|कैसा\s*है|कैसी\s*है|"
    r"क्या\s*बोला|क्या\s*बोलता|क्या\s*चल|के\s*बारे|बताओ|बता\s*ना|याद\s*है|"
    r"kya\s*k(?:a)?rt[aei]|kya\s*kaam|kaun\s*hai|kon\s*h\b|kaisa\s*hai|kaisi\s*hai|"
    r"kya\s*bola|kya\s*bolta|what\s+does|who\s+is|tell\s+me\s+about|about\s+|"
    r"remember|yaad\s*hai|profile)",
    re.IGNORECASE,
)

_BOT_CALL_RE = re.compile(
    r"(^|\s)(baby|babu|jaan|janu|sweety|darling|gf|girlfriend|बॉट|बेबी|जानू|जान|गर्लफ्रेंड)(\s|[?!.,]|$)",
    re.IGNORECASE,
)

_FACT_TRIGGER_RE = re.compile(
    r"(मेरा\s+(?:नाम|एग्जाम|पेपर|बर्थडे|जन्मदिन|ऑफिस|जॉब|काम|कॉलेज|शहर|पसंद)|"
    r"मुझे\s+.{2,35}\s+(?:पसंद|लगता|अच्छा)|मैं\s+.{2,35}\s+(?:करता|करती|हूँ|जा\s*रहा|जा\s*रही|रहता|रहती)|"
    r"\b(?:mera|meri|mujhe|main|i\s+am|i'm|i\s+love|i\s+like|i\s+work|i\s+study|my\s+exam|my\s+birthday|my\s+job|from\s+|live\s+in)\b)",
    re.IGNORECASE,
)

_ZERO_COST_FACT_PATTERNS = (
    (re.compile(r"\b(?:mujhe|muze)\s+([a-zA-Z\u0900-\u097f ]{3,28}?)\s+(?:pasand\s+hai|bahut\s+pasand)\b", re.I), lambda m: f"Likes {m.group(1).strip()}"),
    (re.compile(r"मुझे\s+([\u0900-\u097f a-zA-Z]{3,28}?)\s+(?:पसंद\s+है|बहुत\s+पसंद\s+है)", re.I), lambda m: f"{m.group(1).strip()} पसंद है"),
    (re.compile(r"\bi\s+(?:love|like)\s+([a-zA-Z0-9 ]{3,28}?)(?:[.!,]|$)", re.I), lambda m: f"Likes {m.group(1).strip()}"),
    (re.compile(r"\bkal\s+mera\s+(exam|paper|interview|birthday|bday|match|test)\s+hai\b", re.I), lambda m: f"Mentioned upcoming {m.group(1).lower()}"),
    (re.compile(r"\bmain\s+([a-zA-Z ]{3,24}?)\s+(?:mein|me)\s+(?:rehta|rehti|kaam\s+karta|kaam\s+karti|padhta|padhti)\b", re.I), lambda m: f"Associated with {m.group(1).strip()}"),
)

_BDAY_RE = re.compile(r"^(\d{1,2})[-/.](\d{1,2})$")


def now_tz(offset_min: int = 330) -> datetime:
    return datetime.now(timezone(timedelta(minutes=offset_min)))


def parse_birthday(raw: str) -> Optional[str]:
    """Validate DD-MM birthday format and normalize to zero-padded 'DD-MM'."""
    m = _BDAY_RE.match((raw or "").strip())
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    if not (1 <= month <= 12):
        return None
    max_days = {1: 31, 2: 29, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}[month]
    if not (1 <= day <= max_days):
        return None
    return f"{day:02d}-{month:02d}"


def devanagari_to_latin(text: str) -> str:
    src = text or ""
    if not any("\u0900" <= ch <= "\u097f" for ch in src):
        return src.lower()

    out: List[str] = []
    i = 0
    n = len(src)
    while i < n:
        ch = src[i]
        if i + 1 < n and src[i + 1] == _NUKTA:
            pair = ch + _NUKTA
            if pair in _DEV_CONSONANTS:
                ch = pair
                i += 1
        if ch in _DEV_CONSONANTS:
            out.append(_DEV_CONSONANTS[ch])
            nxt = src[i + 1] if i + 1 < n else ""
            if nxt == _VIRAMA:
                i += 2
                continue
            elif nxt in _DEV_MATRAS:
                out.append(_DEV_MATRAS[nxt])
                i += 2
                continue
            elif nxt and nxt != " " and (nxt in _DEV_CONSONANTS or nxt in _DEV_NASALS):
                out.append("a")
        elif ch in _DEV_VOWELS:
            out.append(_DEV_VOWELS[ch])
        elif ch in _DEV_MATRAS:
            out.append(_DEV_MATRAS[ch])
        elif ch in _DEV_NASALS:
            out.append(_DEV_NASALS[ch])
        else:
            out.append(ch.lower())
        i += 1
    return "".join(out)


def phonetic_key(text: str) -> str:
    latin = devanagari_to_latin(text or "")
    latin = re.sub(r"[^a-z0-9]+", " ", latin).strip()
    latin = latin.replace("ph", "f").replace("w", "v").replace("sh", "s").replace("z", "j")
    latin = latin.replace("ee", "i").replace("oo", "u").replace("aa", "a").replace("uu", "u").replace("ii", "i")
    latin = re.sub(r"(.)\1+", r"\1", latin)
    return latin.strip()


def _skeleton_no_trailing_a(token: str) -> str:
    return token[:-1] if len(token) >= 4 and token.endswith("a") else token


def _tokens(text: str) -> List[str]:
    return [t for t in phonetic_key(text).split() if len(t) >= 2]


def _raw_words(text: str) -> List[str]:
    return [w for w in re.findall(r"[\w@\u0900-\u097f]+", (text or "").lower()) if len(w) >= 2]


def is_member_presence_question(text: str) -> bool:
    return bool(_PRESENCE_RE.search(text or ""))


def is_member_info_question(text: str) -> bool:
    return bool(_INFO_RE.search(text or ""))


def is_bot_called(text: str) -> bool:
    return bool(_BOT_CALL_RE.search(text or ""))


def looks_fact_worthy(text: str) -> bool:
    t = (text or "").strip()
    return 10 <= len(t) <= 240 and bool(_FACT_TRIGGER_RE.search(t))


def extract_quick_regex_fact(text: str) -> Optional[str]:
    """Zero-API-cost personal fact capture for obvious Hindi/Hinglish/English statements."""
    t = (text or "").strip()
    if len(t) < 8 or "?" in t:
        return None
    for pat, builder in _ZERO_COST_FACT_PATTERNS:
        m = pat.search(t)
        if m:
            fact = builder(m).strip()
            if 5 <= len(fact) <= 90:
                return fact
    return None


def compute_fun_title(member: dict) -> str:
    """Assign a fun group title based on saved message count, streak & notes."""
    msgs = int(member.get("msg_count", 0))
    streak = int(member.get("streak_days", 0))
    st = (member.get("status") or "").lower()
    if st == "creator":
        return "Group Boss 👑"
    if st == "administrator":
        return "Squad Captain 🛡️"
    if msgs >= 150:
        return "Group Legend 🔥"
    if streak >= 5:
        return "Chai Partner ☕"
    if msgs >= 60:
        return "Drama Royalty 😂"
    if msgs >= 25:
        return "Masti Machine 🎉"
    if msgs >= 8:
        return "Rising Star ✨"
    return "Silent Ninja 🥷"


def status_label(status: str) -> str:
    mapping = {
        "creator": "Group Owner (group mein hai)",
        "administrator": "Admin (group mein hai)",
        "member": "Active Member (group mein hai)",
        "restricted": "Restricted/Muted (group mein hai)",
        "left": "Left (group chhod chuka hai)",
        "kicked": "Removed/Banned (group se hataya gaya)",
    }
    return mapping.get((status or "").lower(), "Active/Seen (exact status confirm nahi)")


def is_active_status(status: str) -> bool:
    return (status or "").lower() not in {"left", "kicked"}


def match_member_score(query_text: str, member: dict) -> float:
    q_raw = (query_text or "").lower()
    q_tokens = [t for t in _tokens(query_text) if t not in _STOP_WORDS]
    q_raw_words = _raw_words(query_text)

    username = (member.get("username") or "").lower().lstrip("@")
    full_name = (member.get("full_name") or "").strip()
    first_name = (member.get("first_name") or "").strip()

    best = 0.0
    if username and (f"@{username}" in q_raw or username in q_raw_words):
        best = max(best, 1.0)
    if len(full_name) >= 3 and full_name.lower() in q_raw:
        best = max(best, 0.99)
    if len(first_name) >= 3 and first_name.lower() in q_raw_words:
        best = max(best, 0.96)

    name_tokens = _tokens(full_name)
    if username:
        name_tokens.append(phonetic_key(username))

    for nt in name_tokens:
        if len(nt) < 3 or nt in _STOP_WORDS:
            continue
        nt_s = _skeleton_no_trailing_a(nt)
        for qt in q_tokens:
            qt_s = _skeleton_no_trailing_a(qt)
            if qt == nt or qt_s == nt_s:
                best = max(best, 0.95)
            elif len(qt_s) >= 4 and len(nt_s) >= 4:
                ratio = SequenceMatcher(None, qt_s, nt_s).ratio()
                if ratio >= 0.84:
                    best = max(best, ratio * 0.95)
    return best


def find_mentioned_members(query_text: str, members: List[dict], limit: int = 4) -> List[dict]:
    scored: List[Tuple[float, float, dict]] = []
    for m in members:
        score = match_member_score(query_text, m)
        if score >= 0.78:
            scored.append((score, float(m.get("last_seen", 0)), m))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in scored[:limit]]


def should_auto_reply_in_group(text: str, members: List[dict]) -> bool:
    t = (text or "").strip()
    if len(t) < 3:
        return False
    if is_bot_called(t):
        return True
    has_q = is_member_presence_question(t) or is_member_info_question(t)
    if not has_q:
        return False
    if find_mentioned_members(t, members, limit=1):
        return True
    if is_member_presence_question(t) and ("?" in t or "नहीं" in t or "nahi" in t.lower() or "nhi" in t.lower()):
        return True
    return False


def _human_ago(ts: float) -> str:
    if not ts:
        return "unknown"
    diff = max(0, int(time.time() - ts))
    if diff < 60:
        return f"{diff}s pehle"
    if diff < 3600:
        return f"{diff // 60}m pehle"
    if diff < 86400:
        return f"{diff // 3600}h pehle"
    return f"{diff // 86400}d pehle"


def format_member_line(m: dict) -> str:
    name = m.get("full_name") or m.get("first_name") or "Unknown"
    uname = f" (@{m['username']})" if m.get("username") else ""
    st = m.get("status") or "member"
    extras = []
    if m.get("note"):
        extras.append(f"note:{m['note']}")
    if m.get("facts"):
        extras.append("facts:" + "; ".join(m["facts"][-3:]))
    if m.get("birthday"):
        extras.append(f"bday:{m['birthday']}")
    ext_part = f" | {' | '.join(extras)}" if extras else ""
    return f"- {name}{uname} [{st}, msgs:{m.get('msg_count', 0)}, streak:{m.get('streak_days', 0)}, seen:{_human_ago(m.get('last_seen', 0))}]{ext_part}"


def build_group_context_block(
    chat_title: str,
    sender_name: str,
    members: List[dict],
    group_log: List[dict],
    mentioned_members: List[dict],
    live_statuses: Optional[Dict[int, str]] = None,
    max_directory: int = 45,
) -> str:
    live_statuses = live_statuses or {}
    sorted_members = sorted(members, key=lambda m: float(m.get("last_seen", 0)), reverse=True)
    active_count = sum(1 for m in sorted_members if is_active_status(m.get("status", "member")))
    left_count = len(sorted_members) - active_count

    lines = [
        f"GROUP: {chat_title or 'Telegram Group'} | Current speaker: {sender_name}",
        f"REMEMBERED MEMBERS: total={len(sorted_members)} (active/admin={active_count}, left/removed={left_count})",
    ]

    if mentioned_members:
        lines.append("\nMENTIONED MEMBER DETAILS (use this exact data!):")
        for m in mentioned_members:
            uid = int(m.get("user_id", 0))
            st = live_statuses.get(uid) or m.get("status") or "member"
            verified = " (live Telegram check)" if uid in live_statuses else " (saved record)"
            uname = f" @{m['username']}" if m.get("username") else ""
            lines.append(
                f"* {m.get('full_name')}{uname} -> {status_label(st)}{verified}, "
                f"title={compute_fun_title(m)}, msgs={m.get('msg_count', 0)}, "
                f"streak={m.get('streak_days', 0)}d, last_seen={_human_ago(m.get('last_seen', 0))}"
            )
            if m.get("birthday"):
                lines.append(f"  Birthday: {m['birthday']}")
            if m.get("note"):
                lines.append(f"  Manual note: {m['note']}")
            if m.get("facts"):
                lines.append(f"  Auto-learned facts: " + " | ".join(m["facts"][-5:]))
            rec = m.get("recent_msgs") or []
            if rec:
                lines.append("  Recent group messages: " + " | ".join(f'"{r[:100]}"' for r in rec[-5:]))
            else:
                lines.append("  Recent group messages: (abhi tak koi message record nahi hua)")
    else:
        lines.append(
            "\nMENTIONED MEMBER DETAILS: (no exact match in saved directory — if asked about a specific person by name, "
            "do NOT invent fake jobs or facts; jokingly admit you haven't seen that person speak yet!)"
        )

    top_ids = {int(m.get("user_id", 0)) for m in mentioned_members}
    directory = list(mentioned_members)
    for m in sorted_members:
        if len(directory) >= max_directory:
            break
        if int(m.get("user_id", 0)) not in top_ids:
            directory.append(m)
            top_ids.add(int(m.get("user_id", 0)))

    if directory:
        lines.append("\nMEMBER DIRECTORY:")
        for m in directory:
            lines.append(format_member_line(m))

    if group_log:
        lines.append("\nRECENT GROUP CHAT LOG (oldest -> newest):")
        for entry in group_log[-18:]:
            who = entry.get("name") or "Member"
            if entry.get("username"):
                who = f"{who} (@{entry['username']})"
            lines.append(f"[{who}]: {(entry.get('text') or '')[:180]}")

    return "\n".join(lines)
