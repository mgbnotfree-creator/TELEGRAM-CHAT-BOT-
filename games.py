"""Fun, safe group mini-games with offline fallbacks (zero credit burn when needed)."""

import hashlib
import random
from typing import List

TRUTH_BANK = [
    "ग्रुप में सबसे ज़्यादा ओवरएक्टिंग कौन करता है? 😂 सच बोलना!",
    "लास्ट टाइम तुमने किसके मैसेज को 'seen' करके 2 घंटे बाद रिप्लाई किया था?",
    "तुम्हारा सबसे अजीब फ़ोन वॉलपेपर या गैलरी मेम क्या है?",
    "अगर एक दिन के लिए ग्रुप का एडमिन बन जाओ, तो सबसे पहले क्या फनी रूल बनाओगे?",
    "स्कूल/कॉलेज में सबसे ज़्यादा मस्ती किस टीचर की क्लास में की थी?",
    "चाय पसंद है या कॉफी — और अगर कोई गलत ऑप्शन बोले तो क्या करोगे? 😂",
    "सबसे ज़्यादा किस बात पर दोस्त तुम्हारी टांग खींचते हैं?",
    "कभी गलती से किसी गलत ग्रुप में मैसेज भेजकर तुरंत delete किया है?",
]

DARE_BANK = [
    "अगले 3 मैसेज हर लाइन के आख़िर में 'बॉस जी' लिखकर भेजो! 😎",
    "ग्रुप के सबसे शांत मेंबर को टैग करके एक फनी चाय इनवाइट दो! ☕",
    "अभी अपने सबसे ज़्यादा इस्तेमाल होने वाले 3 इमोजी से अपनी आज की हालत बताओ!",
    "बिना कोई शब्द लिखे सिर्फ़ इमोजी से किसी मूवी का नाम समझाओ, सबको गेस करने दो 🎬",
    "ग्रुप के एडमिन की 2 लाइन में इतनी फ़िल्मी तारीफ़ करो कि वो हँस पड़े 😂",
    "अगले 2 मैसेज उल्टे ऑर्डर में शब्द लिखकर भेजो!",
    "अपनी पसंद की एक चाय/खाने की रेसिपी 1 लाइन में इतनी सीरियस लिखो जैसे मास्टरशेफ़ हो!",
]

SHIP_CAPTIONS = [
    (0, 30, "अरे भाई, टॉम & जेरी वाली दोस्ती! लड़ते-लड़ते चाय पियो 😂"),
    (31, 60, "ठीक-ठाक वाइब है — एक मोमोज़ प्लेट और शेयर कर लो तो स्कोर बढ़ जाएगा 🥟"),
    (61, 84, "काफ़ी ज़बरदस्त केमिस्ट्री है! ग्रुप का नया फेवरेट डुओ 🔥"),
    (85, 100, "फुल फ़िल्मी जोड़ी! बैकग्राउंड में वायलिन बजवा दूँ क्या? 😍✨"),
]


def compute_ship_score(name_a: str, name_b: str) -> int:
    """Stable-per-pair fun percentage (0..100)."""
    pair = "|".join(sorted([name_a.strip().lower(), name_b.strip().lower()]))
    digest = hashlib.sha256(pair.encode("utf-8")).hexdigest()
    return int(digest[:6], 16) % 101


def progress_bar(pct: int, width: int = 10) -> str:
    filled = max(0, min(width, round(pct / 100 * width)))
    return "▰" * filled + "▱" * (width - filled)


def fallback_ship_line(pct: int) -> str:
    for lo, hi, line in SHIP_CAPTIONS:
        if lo <= pct <= hi:
            return line
    return "कमाल की जोड़ी है! 😂"


def random_truth() -> str:
    return random.choice(TRUTH_BANK)


def random_dare() -> str:
    return random.choice(DARE_BANK)


def format_leaderboard(members: List[dict], title: str = "Group Leaderboard", limit: int = 10) -> str:
    from group_memory import compute_fun_title
    import html

    top = sorted(
        members,
        key=lambda m: (int(m.get("msg_count", 0)), int(m.get("streak_days", 0))),
        reverse=True,
    )[:limit]
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"🏆 <b>{html.escape(title)}</b>"]
    if not top:
        return "अभी ग्रुप में कोई चैट डेटा नहीं है 😅 थोड़ी मस्ती करो, फिर लिस्ट बनाती हूँ!"
    for idx, m in enumerate(top):
        badge = medals[idx] if idx < 3 else f"#{idx + 1}"
        name = html.escape(m.get("full_name") or "Member")
        msgs = int(m.get("msg_count", 0))
        streak = int(m.get("streak_days", 0))
        fun_t = compute_fun_title(m)
        lines.append(f"{badge} <b>{name}</b> — <code>{msgs}</code> msgs | 🔥 <code>{streak}d</code> | <i>{html.escape(fun_t)}</i>")
    return "\n".join(lines)
