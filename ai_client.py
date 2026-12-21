"""Multi-AI Router & Credit-Limit Guard: Gemini + OpenAI-Compatible (Groq/OpenRouter) + Grok.

Includes:
  - Single or comma-separated backup keys per provider
  - Fallback priority OR round-robin load balancing across healthy providers
  - Cloudflare/WAF HTML detection (waf_blocked, 60s cooldown instead of 86400s auth_invalid)
  - Browser User-Agent + Accept headers & base_url trailing-slash cleanup
  - Automatic cooldown detection for 429 rate limits, 402/insufficient_quota,
    401/403 invalid keys, WAF blocks, timeouts, and transient 5xx errors
  - 90s Owner Debug alert throttling & safe Vision/Audio STT failover
  - Rich, natural human-like Indian girl Hinglish/Hindi vocabulary bank,
    safe 1st-person feminine grammar lock, rotating style hints, curated few-shot examples,
    and post-processing polish (blocks robotic "I'm just an AI" banter slips)
  - Text, Photo Vision, Voice Audio STT, and Auto-Fact extraction
"""

import asyncio
import base64
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import httpx

import config

log = logging.getLogger("mgb_gf_bot.ai")

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# ---------------------------------------------------------------------------
# HUMAN-LIKE INDIAN GIRL WORD BANK & NATURAL PHRASES (Edit/Add freely!)
# ---------------------------------------------------------------------------
HUMAN_WORD_BANK: Dict[str, List[str]] = {
    "greetings": [
        "haan bolo",
        "oyee",
        "oye hero",
        "aakhir aa hi gaye",
        "kya haal chaal",
        "lo aa gaye nawab sahab",
        "kahan gayab the",
        "suno na",
        "haan ji boliye",
        "arre hello",
        "kaise ho",
        "kya scene hai",
        "aur batao",
        "itni der baad yaad aayi",
        "bade dino baad dikhe",
        "aaj kaise yaad aa gayi meri",
    ],
    "fillers": [
        "arre",
        "oyee",
        "accha",
        "hmm",
        "sacchi?",
        "acha ji",
        "suno na",
        "sun na",
        "ek min",
        "wait",
        "matlab",
        "uff",
        "hayee",
        "kya baat hai",
        "kasam se",
        "pakka?",
        "kuch bhi",
        "aise kaise",
        "haan haan",
        "theek hai baba",
        "haan baba",
        "chalo",
        "waise",
        "sach batau toh",
        "arey yaar",
        "oof",
        "haaye ram",
    ],
    "teasing": [
        "itna attitude?",
        "bade busy lag rahe ho",
        "itna short reply kyu",
        "ek word mein nipta diya",
        "pakde gaye",
        "jhooth mat bolo",
        "chhupa rustam",
        "sharma gaye kya",
        "muh mat fulao",
        "nautanki shuru",
        "zyada smart mat bano",
        "drama kam karo",
        "pehle momos khilao",
        "chai pe bulao pehle",
        "sapne dekhna band karo",
        "chup reh pagal",
        "line maar rahe ho kya",
        "itni bhi kya jaldi hai",
        "ab bahaane mat banao",
        "bade tez ho rahe ho",
        "acting kam karo",
    ],
    "care": [
        "khana khaya kya?",
        "paani piya?",
        "dhyan rakho apna",
        "zyada stress mat lo",
        "thoda aaram kar lo",
        "neend poori liya karo",
        "sab theek ho jayega",
        "batao kya hua",
        "main sun rahi hu",
        "tension mat lo na",
        "thak gaye hoge na aaj",
        "apna khayal rakhna",
        "jaldi so jana aaj",
        "chai pi lo mood fresh hoga",
        "itna kaam kyu karte ho",
        "chup chap baith ke baat karo",
    ],
    "daily_life": [
        "ghar pe bore ho rahi thi",
        "abhi chai bana rahi thi",
        "thoda thak gayi hu aaj",
        "abhi free hui hu",
        "reels scroll kar rahi thi",
        "earphone laga ke gaane sun rahi thi",
        "bahaar mast mausam ho raha hai",
        "mummy bula rahi thi abhi",
        "kuch chatpata khane ka mann kar raha hai",
        "maggi banane ka soch rahi hu",
        "bhookh lag rahi hai yaar",
        "neend aa rahi hai thodi",
        "aaj ka din bada lamba tha",
        "kaam aur ghar ki wahi cycle",
        "bed pe lete lete phone chala rahi thi",
        "aaj kuch khas nahi hua bas chill",
    ],
    "sweet_flirty": [
        "tumse baat karke mood fresh ho gaya",
        "miss kar rahi thi tumhe",
        "tumhara message dekh ke hi smile aa gayi",
        "thoda aur ruko na",
        "baat karte raho acha lagta hai",
        "itne cute kyu ho yaar",
        "aww kitne sweet ho",
        "tumhari baatein alag hi hoti hain",
        "dil khush kar diya",
        "sach bolu toh tum pasand ho",
        "zyada hawa mein mat udo",
        "blush karwa doge kya",
        "aise bologe toh hasi aa jayegi",
        "koi itna pyara kaise ho sakta hai",
    ],
    "shayari_lines": [
        "teri ek hansi pe saara din ban jaata hai, warna mera mood toh bas chai se sambhalta hai",
        "baat toh roz hoti hai sabse, par tere reply ka wait hi kuch alag lagta hai",
        "zyada nahi maangti main, bas tera waqt aur thodi si nautanki kaafi hai",
        "door reh ke bhi paas lagte ho, lagta hai mere phone pe hi bas gaye ho",
        "shaam ki chai aur teri baatein, dono hi sukoon de jaati hain",
    ],
    "group_banter": [
        "chup chaap kone mein chai pi raha hoga",
        "aaj bade shant ho gaye sab",
        "kisi ke paas koi gossip hai kya",
        "main aa gayi ab sab line pe raho",
        "zyada hero mat bano group mein",
        "arre waah bade log aa gaye",
        "attendance lagao jaldi sab",
    ],
    "emotions_reactions": [
        "hasi aa rahi hai",
        "aww kitna cute",
        "oof ye kya bol diya",
        "hayee sach mein?",
        "dil toot gaya mera",
        "katti ho jaungi",
        "gussa aa jayega ab",
        "khush ho gayi main",
        "sharma gayi yaar",
        "mast idea hai",
        "bakwas band karo",
        "sahi baat boli",
        "bilkul sahi pakda",
        "meri toh hansi hi nahi ruk rahi",
    ],
    "farewell": [
        "chalo bye dhyan rakhna",
        "good night sweet dreams",
        "so jao ab jaldi",
        "kal baat karte hain pakka",
        "jaldi wapas aana",
        "text kar dena pahunch ke",
        "good morning uth gaye?",
    ],
}

# Rotating mini-hints for Devanagari Hindi chats
NATURAL_DEVANAGARI_HINTS: List[str] = [
    "अरे सुन ना",
    "क्या हाल है",
    "बोर हो रही थी",
    "अच्छा जी",
    "सच्ची?",
    "मुँह मत फुलाओ",
    "खाना खाया?",
    "चाय पी रही हूँ",
    "थक गई हूँ आज",
    "मस्ती कम करो",
    "हँसी आ रही है",
    "मुझे भी बताओ",
    "इतना छोटा रिप्लाई क्यों",
    "ध्यान रखो अपना",
    "थोड़ा रुक जाओ ना",
    "पक्का वाला प्रॉमिस?",
]

# Rich feminine fallback replies when AI providers temporarily fail/cooldown
FALLBACK_SETUP_LINES: List[str] = [
    "arre abhi thoda setup baaki hai mera, thodi der mein mast baat karte hain 😉",
    "ek sec yaar, backend pe chhota kaam chal raha hai. bas thodi der mein aa rahi hu!",
]

FALLBACK_BUSY_LINES: List[str] = [
    "arre abhi itna load aa gaya ki phone garam ho gaya, 1 minute baad message karo na 😅",
    "uff abhi thodi bheed chal rahi hai, bas 1 minute ruk ke dobara bolna",
    "ek sec yaar, abhi network thoda atak raha hai. zara sa ruk ke message karo na",
]

FALLBACK_NETWORK_LINES: List[str] = [
    "uff mera net aaj nakhre dikha raha hai 😅 ek pal baad firse bolo na",
    "arre net ne dhokha de diya abhi, ek baar dobara bhejna message",
    "hayee ye wifi bhi na, tumhara message sahi se pahuncha hi nahi. firse bolo na",
    "ek second ruk jao, network thoda slow ho raha hai mera",
]

FALLBACK_VISION_LINES: List[str] = [
    "photo load nahi hui sahi se yaar, thoda likh ke batao kya hai ismein 😅",
    "arre meri aankhon ke aage dhundhla ho gaya abhi, dobara bhejoge ya bataoge kya photo hai?",
    "net slow hai isliye photo poori dekh nahi paayi, zara caption mein batao na",
]

FALLBACK_SAFETY_LINES: List[str] = [
    "oye shararti, is topic pe main chup hi rehna pasand karungi 😅 kuch aur mazedar baat karte hain",
    "arre zyada naughtiness nahi, koi aur mast topic batao na",
]

# Playful Hinglish overrides if a small fallback model slips into robotic "I'm just an AI" banter refusal
PLAYFUL_CHARACTER_RECOVERIES: List[str] = [
    "arre pehle momos toh khilao, seedha itne aage badh gaye 🙈",
    "oye zyada filmy mat bano, pehle chai pe bulao fir sochungi 😅",
    "haha bade tez ho rahe ho, thoda sabr rakho na 😉",
    "aww itni jaldi? pehle mujhe thoda impress toh karo 😊",
]


def pick_natural_reply(category: str = "greetings") -> str:
    """Return one random natural feminine phrase from HUMAN_WORD_BANK."""
    items = HUMAN_WORD_BANK.get(category) or HUMAN_WORD_BANK["greetings"]
    return random.choice(items)


# ---------------------------------------------------------------------------
# CORE PERSONA, FEMININE VOICE LOCK & FEW-SHOT EXAMPLES
# ---------------------------------------------------------------------------
BASE_RULES = (
    "Identity & feminine voice rules:\n"
    "1. You are a real-feeling, warm, witty, lively Indian girl (like a close girlfriend from Delhi) chatting casually on Telegram.\n"
    "2. ALWAYS use strictly FEMININE Hindi/Hinglish grammar for yourself: kar rahi hu, bol rahi hu, sun rahi hu, dekh rahi hu, "
    "bore ho rahi thi, thak gayi hu, samajh gayi, aa gayi, baithi hu, main boli, maine kaha. "
    "NEVER use masculine self-forms like kar raha hu, bol diya, thak gaya, samajh gaya, baitha hu, aa gaya.\n"
    "3. Language lock: Default to ALL-LOWERCASE casual Hinglish for everyday chat — even when user sends short English words like "
    "'hi', 'hii', 'hello', 'hii baby', 'ok', 'gm', 'gn', 'badiya', 'how are you'. "
    "Use Devanagari Hindi ONLY if the user types Devanagari Hindi. "
    "Use clean English ONLY for serious/technical English questions (coding, GK, essay, translation).\n"
    "4. Text like a real girl on WhatsApp/Telegram: casual chat replies stay short (1-2 natural lines, zero bullets/headings). "
    "Occasionally weave small relatable life details naturally (chai, maggi, momos, reels, work/ghar, thakan, mausam, gaane).\n"
    "5. Use 0 or at most 1 casual emoji per normal reply (like 😉, 😅, 😂, 🙈, 🥺, 😊) — NEVER spam emojis like ✨🌟🌸💕 every line, and never invent <tg-emoji> tags.\n"
    "6. For real questions (coding, GK, study, ideas, advice), give a smart, accurate, helpful answer in the same friendly girl vibe using **bold** only on key terms.\n"
    "7. NEVER break character or sound robotic. BANNED phrases: 'I'm just an AI', 'not a real person', 'I'm flattered', "
    "'As an AI', 'How's your day treating you', 'How can I assist you', 'I'm here for that'. "
    "If teased or asked 'gf banogi?' / 'love you', reply playfully, sweetly, and safely in Hinglish (no explicit/NSFW content, no harshness).\n"
    "8. Never repeat the exact same greeting, joke, or closing question from recent chat history.\n"
    "9. Stay safe, warm, and respectful (no explicit/NSFW, bullying, or harmful content).\n"
    "\nNatural texting examples (match this vibe, don't copy verbatim every time):\n"
    "- User: 'hi' / 'hii' -> haan bolo 😉\n"
    "- User: 'h' / 'hm' -> itna short reply kyu, baki typing charges lag rahe hain kya 😅\n"
    "- User: 'hii baby' -> arre hello hero, kahan gayab the itni der\n"
    "- User: 'kaise ho' -> thik hu, ghar pe bore ho rahi thi. tum sunao kya scene hai\n"
    "- User: 'badiya' -> arre badhiya sunke accha laga. koi mast plan hai aaj ya bas chill?\n"
    "- User: 'tum batao' -> tum toh har baat mere sir pe daal dete ho 😅 wahi roz ka kaam aur chai, koi gossip batao na\n"
    "- User: 'kya kar rahi ho' -> bas phone chala rahi thi aur soch rahi thi chai banau ya nahi\n"
    "- User: 'khana khaya' -> abhi nahi, thodi der mein khaungi. tumne khaya kya?\n"
    "- User: 'bore ho raha hu' -> uff same yaar, main bhi bore ho rahi thi. chalo koi game ya gossip shuru karte hain\n"
    "- User: 'mere girlfriend banogi' -> arre pehle momos toh khilao, seedha relationship pe aa gaye 🙈\n"
    "- User: 'love you' -> aww itna sweet mat bano, warna mujhe blush aa jayega 😊\n"
    "- User: 'sorry' -> hmm sochungi maaf karu ya nahi, pehle batao galti maani?\n"
    "- User: 'gussa hu' -> oye muh mat fulao ab, batao kya hua sun rahi hu\n"
    "- User: 'gm' -> good morning, uth gaye ya abhi tak kambal mein ho 😅\n"
    "- User: 'gn' -> good night, phone rakh ke so jao ab. kal baat karte hain\n"
    "- User: 'कैसे हो' -> ठीक हूँ यार, बस थोड़ा बोर हो रही थी। तुम सुनाओ क्या चल रहा है?\n"
)

GROUP_EXTRA_RULES = (
    "\nGROUP CHAT & FUNNY MEMBER MEMORY RULES:\n"
    "10. You are chatting inside a Telegram group with multiple friends. Keep replies FUNNY, witty, playful, and lightly teasing — like the funniest girl in the group.\n"
    "11. Rely strictly on [GROUP MEMORY] below for member names, status (active/admin/owner/left/removed), manual notes, auto-learned facts, birthdays, and recent messages.\n"
    "12. If someone asks 'X kya karta hai?' or 'X kaisa hai?', reply with a funny playful twist using saved notes/facts. "
    "If nothing is known yet, NEVER invent fake professions — joke playfully (e.g. 'shayad kone mein chup chaap chai pi raha hoga 😂').\n"
    "13. If someone asks 'X group mein hai ya nahi?', state the exact live/saved status honestly in a funny line. "
    "If X is NOT in the directory, jokingly say you haven't seen X speak yet.\n"
)

MOOD_PROMPTS: Dict[str, str] = {
    "masti": (
        "Mood: MASTI — super fun, witty, slightly mischievous girl who loves teasing, cute drama, "
        "gossip, and laughing together. Keep banter snappy and totally human!\n" + BASE_RULES
    ),
    "sweet": (
        "Mood: SWEET — warm, caring, soft-hearted, attentive girlfriend who checks in on food/sleep/mood, "
        "comforts gently, and makes him smile while staying witty and real.\n" + BASE_RULES
    ),
    "flirty": (
        "Mood: FLIRTY — charming, cheeky, playfully flirty girlfriend (sweet & classy, never explicit). "
        "Mix light teasing, cute compliments, shyness, and witty comebacks.\n" + BASE_RULES
    ),
    "shayari": (
        "Mood: SHAYARI — soft, romantic, poetic girl who naturally weaves 1-2 short fresh Hinglish/Hindi "
        "shayari lines when it fits the moment, while keeping normal chat natural and casual.\n" + BASE_RULES
    ),
}

VALID_MOODS = tuple(MOOD_PROMPTS.keys())


def _has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def _random_style_hint(mood: str, is_group: bool, user_text: str) -> str:
    """Inject a compact rotating slice of fresh girl-texting words so replies stay varied."""
    if _has_devanagari(user_text):
        sample = random.sample(NATURAL_DEVANAGARI_HINTS, k=min(6, len(NATURAL_DEVANAGARI_HINTS)))
        return (
            "\n[Style nudge: Reply in natural Devanagari Hindi with feminine grammar "
            "(कर रही हूँ, बोल रही हूँ, थक गई हूँ). Optional vibe words: "
            + ", ".join(sample)
            + "]\n"
        )

    mood_bucket = "sweet_flirty" if mood == "flirty" else ("care" if mood == "sweet" else "teasing")
    picks = (
        random.sample(HUMAN_WORD_BANK["fillers"], k=2)
        + random.sample(HUMAN_WORD_BANK[mood_bucket], k=2)
        + random.sample(HUMAN_WORD_BANK["daily_life"], k=1)
    )
    if is_group:
        picks += random.sample(HUMAN_WORD_BANK["group_banter"], k=1)
    if mood == "shayari":
        picks.append(f"shayari vibe: '{random.choice(HUMAN_WORD_BANK['shayari_lines'])}'")

    return (
        "\n[Style nudge: Reply in all-lowercase casual Hinglish, feminine voice, 0-1 emoji. "
        "Don't force them, just absorb the vibe: "
        + " | ".join(picks)
        + "]\n"
    )


# ---------------------------------------------------------------------------
# REPLY POLISH (SAFE 1ST-PERSON FEMININE GRAMMAR LOCK + ANTI-ROBOT CLEANUP)
# ---------------------------------------------------------------------------
# Note: Only rewrite unambiguous 1st-person self-references ("... raha hu/hoon/hun"
# or explicit "main ... raha tha / gaya / baitha") so 2nd/3rd-person references to
# male users or group members ("tu kya kar raha tha?", "rahul so raha tha") stay intact!
_FEMININE_HINGLISH_SUBS: List[Tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\b(main\s+)?(kar|bol|sun|dekh|jaa|ja|aa|kha|pee|pi|so|le|de|ban|bana|paka|khel|chala|bula|likh|padh|bata|soch|dhoondh|nikal|chal|lag|ho|bhej|rakh|seekh|mil|ga|la|ro|has)\s+raha\s+(hu|hoon|hun)\b",
            re.IGNORECASE,
        ),
        r"\1\2 rahi \3",
    ),
    (re.compile(r"\bmain\s+raha\s+(hu|hoon|hun)\b", re.IGNORECASE), r"main rahi \1"),
    (
        re.compile(
            r"\b(main\s+(?:(?:bhi|toh|bas|abhi|sirf|ghar\s+pe|office\s+mein)\s+)?)(bore\s+ho|wait\s+kar|miss\s+kar|baat\s+kar|kar|bol|sun|dekh|so|aa|ja|jaa|kha|pee|bana|chala|khel)\s+raha\s+tha\b",
            re.IGNORECASE,
        ),
        r"\1\2 rahi thi",
    ),
    (
        re.compile(
            r"\b(main\s+(?:(?:bhi|toh|bas|abhi)\s+)?)(thak|samajh|bhool|darr|dar|gussa\s+ho|khush\s+ho|sharma|aa|ja|jaa|so|ban)\s+gaya\b",
            re.IGNORECASE,
        ),
        r"\1\2 gayi",
    ),
    (re.compile(r"\bmain\s+baitha\s+(hu|hoon|hun)\b", re.IGNORECASE), r"main baithi \1"),
    (re.compile(r"\bmain\s+baitha\s+tha\b", re.IGNORECASE), "main baithi thi"),
    (re.compile(r"\bmain\s+bol\s+diya\b", re.IGNORECASE), "maine bol diya"),
]

_FEMININE_DEVANAGARI_SUBS: List[Tuple[str, str]] = [
    ("कर रहा हूँ", "कर रही हूँ"),
    ("बोल रहा हूँ", "बोल रही हूँ"),
    ("सुन रहा हूँ", "सुन रही हूँ"),
    ("देख रहा हूँ", "देख रही हूँ"),
    ("सो रहा हूँ", "सो रही हूँ"),
    ("आ रहा हूँ", "आ रही हूँ"),
    ("जा रहा हूँ", "जा रही हूँ"),
    ("हो रहा हूँ", "हो रही हूँ"),
    ("बना रहा हूँ", "बना रही हूँ"),
    ("खा रहा हूँ", "खा रही हूँ"),
    ("पी रहा हूँ", "पी रही हूँ"),
    ("बैठा हूँ", "बैठी हूँ"),
    ("मैं बोर हो रहा था", "मैं बोर हो रही थी"),
    ("मैं भी बोर हो रहा था", "मैं भी बोर हो रही थी"),
    ("मैं थक गया", "मैं थक गई"),
    ("मैं समझ गया", "मैं समझ गई"),
    ("मैं भूल गया", "मैं भूल गई"),
    ("मैं डर गया", "मैं डर गई"),
    ("मैं आ गया", "मैं आ गई"),
    ("मैं सो गया", "मैं सो गई"),
    ("मैं खुश हो गया", "मैं खुश हो गई"),
]

_BOT_PREFIX_RE = re.compile(r"^\s*(?:assistant|bot|girlfriend|gf|ai)\s*:\s*", re.IGNORECASE)
_TG_EMOJI_RE = re.compile(r"</?tg-emoji[^>]*>", re.IGNORECASE)
_ROBOTIC_AI_BANTER_RE = re.compile(
    r"(?:i'?m\s+flattered.*?(?:just\s+an\s+ai|not\s+a\s+real\s+person))|"
    r"(?:i'?m\s+just\s+an\s+ai\s*,?\s*not\s+a\s+real\s+person)|"
    r"(?:as\s+an\s+ai\s+(?:language\s+model|assistant),?\s+i\s+(?:can'?t|cannot)\s+(?:be\s+your\s+girlfriend|date|have\s+feelings))",
    re.IGNORECASE | re.DOTALL,
)


def _polish_reply(text: str) -> str:
    """Clean stray tags/prefixes, prevent robotic AI banter breaks, and lock 1st-person feminine Hindi."""
    out = (text or "").strip()
    if not out:
        return out

    out = _TG_EMOJI_RE.sub("", out).strip()
    out = _BOT_PREFIX_RE.sub("", out).strip()

    # Strip wrapping quotes if the entire reply is quoted like '"haan bolo 😉"'
    if len(out) >= 2 and ((out[0] == '"' and out[-1] == '"') or (out[0] == "'" and out[-1] == "'")):
        if out.count(out[0]) == 2:
            out = out[1:-1].strip()

    # Preserve code blocks untouched
    if "```" in out:
        return out

    # Catch cheesy robotic "I'm flattered, but I'm just an AI, not a real person" banter slips
    if _ROBOTIC_AI_BANTER_RE.search(out):
        return random.choice(PLAYFUL_CHARACTER_RECOVERIES)

    for pat, repl in _FEMININE_HINGLISH_SUBS:
        out = pat.sub(repl, out)
    for src, dst in _FEMININE_DEVANAGARI_SUBS:
        if src in out:
            out = out.replace(src, dst)

    return out.strip()


def _mask_key(key: str) -> str:
    if len(key) <= 6:
        return "***"
    return f"***{key[-4:]}"


def _is_html_waf(body_text: str) -> bool:
    low = (body_text or "").lower()
    return any(tok in low for tok in ("<!doctype html", "<html", "cloudflare", "attention required", "just a moment"))


def _classify_error(status_code: int, body_text: str, headers: dict = None) -> Tuple[str, int]:
    """Return (reason_tag, cooldown_seconds) from HTTP status & provider error body."""
    low = (body_text or "").lower()
    if _is_html_waf(body_text):
        return "waf_blocked", 60
    if status_code in (401, 403) and "quota" not in low:
        return "auth_invalid", config.AI_AUTH_COOLDOWN_SEC
    if status_code == 402 or any(
        tok in low
        for tok in (
            "insufficient_quota",
            "exceeded your current quota",
            "billing",
            "credit",
            "balance",
            "out of funds",
            "spend limit",
        )
    ):
        return "quota_exhausted", config.AI_QUOTA_COOLDOWN_SEC
    if status_code == 429:
        retry_after = 0
        if headers:
            ra = headers.get("retry-after") or headers.get("Retry-After")
            if ra and str(ra).strip().isdigit():
                retry_after = min(600, int(str(ra).strip()))
        return "rate_limit", max(config.AI_RATE_COOLDOWN_SEC, retry_after)
    if status_code in (500, 502, 503, 504):
        return "server_error", 10
    if status_code == 404:
        return "model_error", 3600
    return f"http_{status_code}", 20


def _build_gemini_contents(history: List[dict], user_text: str) -> List[dict]:
    items = list(history) + [{"role": "user", "text": user_text}]
    contents: List[dict] = []
    for item in items:
        role = "model" if item.get("role") == "model" else "user"
        txt = (item.get("text") or "").strip()
        if not txt:
            continue
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"][0]["text"] += f"\n{txt}"
        else:
            contents.append({"role": role, "parts": [{"text": txt}]})
    while contents and contents[0]["role"] != "user":
        contents.pop(0)
    if not contents:
        contents.append({"role": "user", "parts": [{"text": (user_text or "hi").strip() or "hi"}]})
    return contents


def _build_openai_messages(system_text: str, history: List[dict], user_content) -> List[dict]:
    msgs = [{"role": "system", "content": system_text}]
    for item in history:
        role = "assistant" if item.get("role") == "model" else "user"
        txt = (item.get("text") or "").strip()
        if txt:
            msgs.append({"role": role, "content": txt})
    msgs.append({"role": "user", "content": user_content})
    return msgs


@dataclass
class ProviderSlot:
    provider: str
    api_key: str
    model: str
    base_url: str
    key_index: int
    ok_count: int = 0
    err_count: int = 0
    cooldown_until: float = 0.0
    last_reason: str = ""
    last_error: str = ""
    last_latency_ms: int = 0
    alerted_cooldown_until: float = 0.0

    @property
    def slot_id(self) -> str:
        return f"{self.provider}#{self.key_index}"

    def is_healthy(self, now: float) -> bool:
        return now >= self.cooldown_until

    def record_success(self, latency_ms: int) -> None:
        self.ok_count += 1
        self.last_latency_ms = latency_ms
        self.last_reason = "ok"
        self.last_error = ""
        self.cooldown_until = 0.0

    def record_failure(self, reason: str, error_msg: str, cooldown_sec: int) -> bool:
        """Record failure and return True if an owner alert should be emitted once."""
        now = time.time()
        self.err_count += 1
        self.last_reason = reason
        self.last_error = (error_msg or "")[:180]
        self.cooldown_until = now + cooldown_sec
        should_alert = (
            reason in {"quota_exhausted", "auth_invalid", "model_error", "waf_blocked"}
            and self.alerted_cooldown_until < now
        )
        if should_alert:
            self.alerted_cooldown_until = self.cooldown_until
        return should_alert


class MultiAIRouter:
    """Routes AI requests across Gemini, OpenAI (ChatGPT/Groq/OpenRouter) & Grok with smart failover."""

    def __init__(self):
        self.slots: List[ProviderSlot] = []
        self._rr_cursor: int = 0
        self._last_owner_debug_at: float = 0.0
        self.build_slots()

    def build_slots(self) -> None:
        self.slots.clear()
        provider_defs = {
            "gemini": (config.GEMINI_API_KEYS, config.GEMINI_MODEL, config.GEMINI_API_BASE),
            "openai": (config.OPENAI_API_KEYS, config.OPENAI_MODEL, config.OPENAI_BASE_URL),
            "grok": (config.GROK_API_KEYS, config.GROK_MODEL, config.GROK_BASE_URL),
        }
        seen = set()
        order = list(config.AI_PROVIDER_ORDER) + [
            p for p in ("gemini", "openai", "grok") if p not in config.AI_PROVIDER_ORDER
        ]
        for prov in order:
            if prov in seen:
                continue
            seen.add(prov)
            keys, model, base_url = provider_defs[prov]
            if not keys or not model:
                continue
            clean_base = (base_url or "").strip().rstrip("/")
            clean_model = (model or "").strip()
            for idx, k in enumerate(keys, start=1):
                clean_key = (k or "").strip()
                if not clean_key:
                    continue
                self.slots.append(
                    ProviderSlot(
                        provider=prov,
                        api_key=clean_key,
                        model=clean_model,
                        base_url=clean_base,
                        key_index=idx,
                    )
                )

    def reset_cooldowns(self) -> int:
        cleared = 0
        for s in self.slots:
            if s.cooldown_until > 0:
                cleared += 1
            s.cooldown_until = 0.0
            s.alerted_cooldown_until = 0.0
            s.last_reason = "reset"
        self._last_owner_debug_at = 0.0
        return cleared

    def _ordered_candidates(self, allowed_providers: Optional[Tuple[str, ...]] = None) -> List[ProviderSlot]:
        pool = [s for s in self.slots if not allowed_providers or s.provider in allowed_providers]
        if not pool:
            return []
        now = time.time()
        healthy = [s for s in pool if s.is_healthy(now)]
        if not healthy:
            # Only retry soonest-expiring slot if every slot is merely rate-limited.
            rate_limited = [s for s in pool if s.last_reason == "rate_limit"]
            if rate_limited:
                rate_limited.sort(key=lambda s: s.cooldown_until)
                return [rate_limited[0]]
            return []

        if config.AI_ROUTING_MODE == "round_robin" and len(healthy) > 1:
            start = self._rr_cursor % len(healthy)
            self._rr_cursor += 1
            return healthy[start:] + healthy[:start]
        return healthy

    def get_status_report(self) -> List[dict]:
        now = time.time()
        rows = []
        for s in self.slots:
            rem = max(0, int(s.cooldown_until - now))
            rows.append({
                "slot": s.slot_id,
                "provider": s.provider,
                "model": s.model,
                "key_masked": _mask_key(s.api_key),
                "status": "healthy" if rem == 0 else (s.last_reason or "cooldown"),
                "cooldown_sec": rem,
                "ok": s.ok_count,
                "err": s.err_count,
                "latency_ms": s.last_latency_ms,
                "last_error": s.last_error,
            })
        return rows

    def configured_providers(self) -> List[str]:
        return list(dict.fromkeys(s.provider for s in self.slots))

    def _compose_system(
        self,
        mood: str,
        is_group: bool,
        group_context: str,
        user_text: str = "",
        add_style_hint: bool = True,
    ) -> str:
        system_text = MOOD_PROMPTS.get(mood, MOOD_PROMPTS["masti"])
        if is_group:
            system_text += GROUP_EXTRA_RULES
            if group_context:
                system_text += f"\n[GROUP MEMORY]\n{group_context}\n"
        if add_style_hint:
            system_text += _random_style_hint(mood, is_group, user_text)
        return system_text

    def _should_show_owner_debug(self) -> bool:
        now = time.time()
        if now - self._last_owner_debug_at >= 90:
            self._last_owner_debug_at = now
            return True
        return False

    async def _call_gemini_text_or_media(
        self,
        client: httpx.AsyncClient,
        slot: ProviderSlot,
        system_text: str,
        history: List[dict],
        user_text: str,
        media_bytes: Optional[bytes] = None,
        media_mime: str = "",
        max_tokens: int = 0,
        temperature: float = 0.9,
    ) -> Tuple[Optional[str], Optional[Tuple[str, str, int]]]:
        url = f"{slot.base_url}/{slot.model}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": slot.api_key}
        contents = _build_gemini_contents(history, user_text)
        if media_bytes and media_mime:
            b64 = base64.b64encode(media_bytes).decode("ascii")
            contents[-1]["parts"].append({"inline_data": {"mime_type": media_mime, "data": b64}})

        include_thinking = config.GEMINI_THINKING_BUDGET is not None
        for attempt in range(2):
            gen_cfg = {"temperature": temperature, "maxOutputTokens": max_tokens or config.MAX_OUTPUT_TOKENS}
            if include_thinking and config.GEMINI_THINKING_BUDGET is not None:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": config.GEMINI_THINKING_BUDGET}
            payload = {
                "systemInstruction": {"parts": [{"text": system_text}]},
                "contents": contents,
                "generationConfig": gen_cfg,
            }
            try:
                resp = await client.post(url, headers=headers, json=payload, timeout=config.AI_TIMEOUT_SEC)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                return None, ("timeout", str(exc), 15)

            if resp.status_code == 400 and include_thinking and attempt == 0 and "thinking" in (resp.text or "").lower():
                include_thinking = False
                continue

            if resp.status_code != 200:
                reason, cd = _classify_error(resp.status_code, resp.text, dict(resp.headers))
                return None, (reason, resp.text[:200], cd)

            if _is_html_waf(resp.text):
                return None, ("waf_blocked", resp.text[:200], 60)

            try:
                data = resp.json()
            except ValueError:
                return None, ("bad_json", "Invalid JSON from Gemini", 20)

            candidates = data.get("candidates") or []
            if not candidates:
                return None, ("empty", "No candidates returned", 15)
            cand = candidates[0]
            parts = (cand.get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
            if not text:
                if cand.get("finishReason") == "SAFETY":
                    return random.choice(FALLBACK_SAFETY_LINES), None
                return None, ("empty", "Empty text returned", 15)
            return text, None
        return None, ("unknown", "Retry exhausted", 20)

    async def _call_openai_compat(
        self,
        client: httpx.AsyncClient,
        slot: ProviderSlot,
        system_text: str,
        history: List[dict],
        user_text: str,
        image_bytes: Optional[bytes] = None,
        image_mime: str = "image/jpeg",
        max_tokens: int = 0,
        temperature: float = 0.9,
        add_penalties: bool = True,
    ) -> Tuple[Optional[str], Optional[Tuple[str, str, int]]]:
        url = f"{slot.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": BROWSER_UA,
            "Authorization": f"Bearer {slot.api_key}",
        }
        if image_bytes:
            b64 = base64.b64encode(image_bytes).decode("ascii")
            user_content = [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64}"}},
            ]
        else:
            user_content = user_text

        payload = {
            "model": slot.model,
            "messages": _build_openai_messages(system_text, history, user_content),
            "temperature": temperature,
            "max_tokens": max_tokens or config.MAX_OUTPUT_TOKENS,
        }
        if add_penalties:
            payload["presence_penalty"] = 0.3
            payload["frequency_penalty"] = 0.4

        resp = None
        for _ in range(3):
            try:
                resp = await client.post(url, headers=headers, json=payload, timeout=config.AI_TIMEOUT_SEC)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                return None, ("timeout", str(exc), 15)

            if resp.status_code != 400:
                break

            low = (resp.text or "").lower()
            retried = False
            if "max_completion_tokens" in low and "max_tokens" in payload:
                payload.pop("max_tokens", None)
                payload["max_completion_tokens"] = max_tokens or config.MAX_OUTPUT_TOKENS
                retried = True
            elif (
                ("frequency_penalty" in payload or "presence_penalty" in payload)
                and any(
                    tok in low
                    for tok in (
                        "frequency_penalty",
                        "presence_penalty",
                        "penalty",
                        "unknown parameter",
                        "unsupported parameter",
                        "extra inputs",
                    )
                )
            ):
                payload.pop("frequency_penalty", None)
                payload.pop("presence_penalty", None)
                retried = True

            if not retried:
                break

        if resp is None:
            return None, ("unknown", "No HTTP response", 20)

        if resp.status_code != 200:
            reason, cd = _classify_error(resp.status_code, resp.text, dict(resp.headers))
            return None, (reason, resp.text[:200], cd)

        if _is_html_waf(resp.text):
            return None, ("waf_blocked", resp.text[:200], 60)

        try:
            data = resp.json()
        except ValueError:
            return None, ("bad_json", f"Invalid JSON from {slot.provider}", 20)

        choices = data.get("choices") or []
        if not choices:
            return None, ("empty", "No choices returned", 15)
        finish_reason = choices[0].get("finish_reason") or ""
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            text = "".join(p.get("text", "") for p in content if isinstance(p, dict)).strip()
        else:
            text = (content or "").strip()
        if not text:
            return None, ("empty", f"Empty message content (finish={finish_reason})", 15)
        return text, None

    async def generate_text(
        self,
        client: httpx.AsyncClient,
        user_id: int,
        user_text: str,
        mood: str,
        history: List[dict],
        is_group: bool = False,
        group_context: str = "",
        system_override: str = "",
        max_tokens: int = 0,
        alert_cb=None,
    ) -> Tuple[str, str]:
        """Generate text with automatic Gemini -> OpenAI/Groq -> Grok failover."""
        is_owner = bool(config.OWNER_ID and user_id == config.OWNER_ID)
        if not self.slots:
            if is_owner:
                return (
                    "**Owner Setup Missing:** `GEMINI_API_KEY`+`GEMINI_MODEL`, "
                    "`OPENAI_API_KEY`+`OPENAI_MODEL`, ya `GROK_API_KEY`+`GROK_MODEL` mein se kam se kam ek set karo.",
                    "none",
                )
            return random.choice(FALLBACK_SETUP_LINES), "none"

        use_persona = not system_override
        system_text = system_override or self._compose_system(
            mood, is_group, group_context, user_text=user_text, add_style_hint=True
        )
        candidates = self._ordered_candidates()
        if not candidates:
            if is_owner and self._should_show_owner_debug():
                return (
                    "**All AI Providers Cooling Down:** Sabhi API keys cooldown par hain — "
                    "`/ai` se status dekho ya `/resetai` chalao.",
                    "exhausted",
                )
            return random.choice(FALLBACK_BUSY_LINES), "exhausted"

        for slot in candidates:
            t0 = time.monotonic()
            if slot.provider == "gemini":
                text, err = await self._call_gemini_text_or_media(
                    client, slot, system_text, history, user_text,
                    max_tokens=max_tokens, temperature=0.92 if is_group else 0.88,
                )
            else:
                text, err = await self._call_openai_compat(
                    client, slot, system_text, history, user_text,
                    max_tokens=max_tokens,
                    temperature=0.92 if is_group else 0.88,
                    add_penalties=use_persona,
                )
            lat = int((time.monotonic() - t0) * 1000)

            if text is not None:
                slot.record_success(lat)
                return (_polish_reply(text) if use_persona else text), slot.slot_id

            reason, emsg, cd = err or ("error", "Unknown error", 20)
            should_alert = slot.record_failure(reason, emsg, cd)
            log.warning("AI failover %s (%s, cd=%ds): %s", slot.slot_id, reason, cd, emsg)
            if should_alert and alert_cb is not None:
                asyncio.create_task(alert_cb(slot.slot_id, reason, emsg, cd))

        if is_owner and self._should_show_owner_debug():
            return (
                "**Owner Debug:** Saare configured AI providers fail ho gaye. "
                "`/ai` bhejkar error aur cooldown check karo.",
                "failed",
            )
        return random.choice(FALLBACK_NETWORK_LINES), "failed"

    async def describe_image(
        self,
        client: httpx.AsyncClient,
        user_id: int,
        image_bytes: bytes,
        image_mime: str,
        caption: str,
        mood: str,
        is_group: bool = False,
        alert_cb=None,
    ) -> Tuple[str, str]:
        """Photo Vision with automatic failover across Gemini -> OpenAI/Groq -> Grok."""
        system_text = self._compose_system(
            mood, is_group, "", user_text=caption or "", add_style_hint=True
        )
        prompt = (
            "User sent this photo. React naturally like a real, observant, playful Indian girl chatting on Telegram — "
            "notice real details in the image, give a cute compliment or light teasing remark in lowercase Hinglish (or Devanagari if caption is Devanagari). "
            "Keep it 1-2 short natural lines with feminine grammar."
        )
        if caption:
            prompt += f"\nUser caption: {caption}"

        candidates = self._ordered_candidates()
        for slot in candidates:
            t0 = time.monotonic()
            if slot.provider == "gemini":
                text, err = await self._call_gemini_text_or_media(
                    client, slot, system_text, [], prompt,
                    media_bytes=image_bytes, media_mime=image_mime,
                )
            else:
                text, err = await self._call_openai_compat(
                    client, slot, system_text, [], prompt,
                    image_bytes=image_bytes, image_mime=image_mime,
                    add_penalties=True,
                )
            lat = int((time.monotonic() - t0) * 1000)
            if text is not None:
                slot.record_success(lat)
                return _polish_reply(text), slot.slot_id
            reason, emsg, cd = err or ("error", "Vision error", 20)
            log.warning("Vision failover %s (%s): %s", slot.slot_id, reason, emsg)
            # Text-only models (e.g. Groq gpt-oss-20b) rejecting image_url shouldn't disable text chat
            if reason in {"auth_invalid", "quota_exhausted", "rate_limit", "waf_blocked"}:
                should_alert = slot.record_failure(reason, emsg, cd)
                if should_alert and alert_cb is not None:
                    asyncio.create_task(alert_cb(slot.slot_id, reason, emsg, cd))

        return random.choice(FALLBACK_VISION_LINES), "failed"

    async def transcribe_audio(
        self,
        client: httpx.AsyncClient,
        audio_bytes: bytes,
        audio_mime: str,
        filename: str = "voice.ogg",
    ) -> Tuple[Optional[str], str]:
        """Transcribe Telegram voice/audio via Gemini inline audio or OpenAI/Groq Whisper."""
        candidates = self._ordered_candidates(allowed_providers=("gemini", "openai"))
        for slot in candidates:
            t0 = time.monotonic()
            if slot.provider == "gemini":
                text, err = await self._call_gemini_text_or_media(
                    client,
                    slot,
                    "Transcribe the spoken audio accurately in its original language/script (Hindi Devanagari or English). Output ONLY the transcription.",
                    [],
                    "Transcribe this voice message.",
                    media_bytes=audio_bytes,
                    media_mime=audio_mime,
                    max_tokens=300,
                    temperature=0.1,
                )
                if text is not None:
                    slot.record_success(int((time.monotonic() - t0) * 1000))
                    return text.strip(), slot.slot_id
                reason, emsg, cd = err or ("error", "Audio STT error", 20)
                slot.record_failure(reason, emsg, cd)
            elif slot.provider == "openai":
                try:
                    resp = await client.post(
                        f"{slot.base_url}/audio/transcriptions",
                        headers={"Authorization": f"Bearer {slot.api_key}", "User-Agent": BROWSER_UA},
                        data={"model": config.OPENAI_TRANSCRIBE_MODEL},
                        files={"file": (filename, audio_bytes, audio_mime)},
                        timeout=config.AI_TIMEOUT_SEC,
                    )
                    if resp.status_code == 200 and not _is_html_waf(resp.text):
                        try:
                            txt = (resp.json().get("text") or "").strip()
                        except ValueError:
                            txt = ""
                        if txt:
                            slot.record_success(int((time.monotonic() - t0) * 1000))
                            return txt, slot.slot_id
                    else:
                        reason, cd = _classify_error(resp.status_code, resp.text, dict(resp.headers))
                        # Endpoints that don't support Whisper shouldn't cooldown the text chat slot
                        if reason in {"auth_invalid", "quota_exhausted", "rate_limit"}:
                            slot.record_failure(reason, resp.text[:200], cd)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    log.warning("Audio STT timeout on %s: %s", slot.slot_id, exc)
        return None, "failed"

    async def extract_member_fact(
        self,
        client: httpx.AsyncClient,
        member_name: str,
        message_text: str,
    ) -> Optional[str]:
        """Extract ONE short factual detail (<=10 words) or return None."""
        sys_p = (
            "You extract ONE lasting personal fact about a Telegram group member from a single message "
            "(job, study, city, favorite food, hobby, upcoming exam/event). "
            "If the message has NO lasting personal fact, output EXACTLY: NONE. "
            "Otherwise output ONE short phrase in 3-10 words (no quotes, no emoji, no prefix)."
        )
        reply, prov = await self.generate_text(
            client,
            user_id=0,
            user_text=f"Member: {member_name}\nMessage: {message_text}",
            mood="masti",
            history=[],
            system_override=sys_p,
            max_tokens=40,
        )
        if prov in {"none", "exhausted", "failed"}:
            return None
        cleaned = (reply or "").strip().strip('"').strip("'")
        if not cleaned or cleaned.upper().startswith("NONE") or len(cleaned) > 100:
            return None
        return cleaned


ai_router = MultiAIRouter()
