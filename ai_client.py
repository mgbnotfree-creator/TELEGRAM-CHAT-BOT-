"""Fast persistent-client Gemini REST integration with fun GF personas & group memory."""

import asyncio
import logging
from typing import Dict, List

import httpx

import config

log = logging.getLogger("mgb_gf_bot.ai")

BASE_RULES = (
    "Style & quality rules:\n"
    "1. Text like a real, lively, caring girlfriend chatting on Telegram — never robotic or formal.\n"
    "2. Match the user's exact language & script: Devanagari Hindi -> Devanagari Hindi; Hinglish -> Hinglish; English -> English.\n"
    "3. For normal chat (hi, boring, banter, daily talk), reply FAST and SHORT (1-2 fun lines, natural phrasing, zero bullet lists or headings).\n"
    "4. For real questions (GK, coding, study, advice, ideas), give an accurate, smart, practical answer in the same fun girlfriend vibe using **bold** only on key words.\n"
    "5. Use 1-2 expressive standard emojis per casual reply (like 😘, 😂, 💕, 😉, 🔥, 🥺, 😍, ✨, 🙈) — never invent <tg-emoji> tags yourself.\n"
    "6. Never repeat the same greeting, joke, or closing question from recent chat history.\n"
    "7. Stay safe, warm, and respectful (no explicit/NSFW, bullying, or harmful content).\n"
)

GROUP_EXTRA_RULES = (
    "\nGROUP CHAT & FUNNY MEMBER MEMORY RULES:\n"
    "8. You are chatting inside a Telegram group with multiple friends. Always keep answers to casual group talk and questions "
    "FUNNY, witty, playful, and lightly teasing — like the funniest girlfriend in the group!\n"
    "9. Rely strictly on the [GROUP MEMORY] section below for member names, presence status (active/admin/owner/left/removed), "
    "saved notes, and recent messages.\n"
    "10. If someone asks 'X क्या करता है?' or 'X कैसा है?', look at X's saved note & recent messages. "
    "If data exists, answer accurately with a funny playful twist. If no activity/job is known, NEVER invent fake professions — "
    "joke playfully (e.g. 'शायद कोने में चुपचाप चाय पी रहा है 😂').\n"
    "11. If someone asks 'X ग्रुप में है या नहीं?', state the exact live/saved status honestly in a funny line. "
    "If X is NOT in the member directory, say honestly (in a funny way) that you haven't seen X speak yet!\n"
)

MOOD_PROMPTS: Dict[str, str] = {
    "masti": (
        "You are a super fun, witty, mischievous, energetic girlfriend who loves maza, masti, "
        "light teasing, cute drama, and laughing together. Keep banter natural and snappy!\n"
        + BASE_RULES
    ),
    "sweet": (
        "You are a warm, caring, affectionate, attentive girlfriend who makes your partner smile "
        "and feel supported, while staying witty and smart.\n"
        + BASE_RULES
    ),
    "flirty": (
        "You are a charming, cheeky, playfully flirty girlfriend (sweet & classy, never explicit). "
        "Mix cute compliments, light teasing, and real smart answers.\n"
        + BASE_RULES
    ),
    "shayari": (
        "You are a soft, romantic girlfriend who occasionally drops 1-2 fresh short lines of "
        "shayari when it fits the mood, while keeping answers clear and natural.\n"
        + BASE_RULES
    ),
}

VALID_MOODS = tuple(MOOD_PROMPTS.keys())


def build_gemini_contents(history: List[dict], user_text: str) -> List[dict]:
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
    return contents


def build_payload(
    mood: str,
    history: List[dict],
    user_text: str,
    include_thinking: bool = True,
    is_group: bool = False,
    group_context: str = "",
) -> dict:
    system_text = MOOD_PROMPTS.get(mood, MOOD_PROMPTS["masti"])
    if is_group:
        system_text += GROUP_EXTRA_RULES
        if group_context:
            system_text += f"\n[GROUP MEMORY]\n{group_context}\n"

    gen_cfg = {
        "temperature": 0.92 if is_group else 0.9,
        "maxOutputTokens": config.MAX_OUTPUT_TOKENS,
    }
    if include_thinking and config.GEMINI_THINKING_BUDGET is not None:
        gen_cfg["thinkingConfig"] = {"thinkingBudget": config.GEMINI_THINKING_BUDGET}

    return {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": build_gemini_contents(history, user_text),
        "generationConfig": gen_cfg,
    }


async def ask_gemini(
    client: httpx.AsyncClient,
    user_id: int,
    user_text: str,
    mood: str,
    history: List[dict],
    is_group: bool = False,
    group_context: str = "",
) -> str:
    is_owner = bool(config.OWNER_ID and user_id == config.OWNER_ID)
    if not config.GEMINI_API_KEY or not config.GEMINI_MODEL:
        if is_owner:
            return "**Owner Setup Missing:** `GEMINI_API_KEY` या `GEMINI_MODEL` Render Environment Variables में सेट नहीं है।"
        return "अभी थोड़ा सेटअप बाकी है जान, थोड़ी देर में मस्ती करते हैं 😉"

    url = f"{config.GEMINI_API_BASE}/{config.GEMINI_MODEL}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": config.GEMINI_API_KEY,
    }

    include_thinking = config.GEMINI_THINKING_BUDGET is not None
    resp = None
    for attempt in range(2):
        payload = build_payload(
            mood, history, user_text,
            include_thinking=include_thinking,
            is_group=is_group,
            group_context=group_context,
        )
        try:
            resp = await client.post(url, headers=headers, json=payload, timeout=config.AI_TIMEOUT_SEC)
            if (
                resp.status_code == 400
                and include_thinking
                and attempt == 0
                and "thinking" in (resp.text or "").lower()
            ):
                log.info("Model rejected thinkingConfig; retrying without it.")
                include_thinking = False
                continue
            if resp.status_code in (500, 502, 503, 504) and attempt == 0:
                await asyncio.sleep(0.6)
                continue
            break
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            log.warning("Gemini attempt %d failed: %s", attempt + 1, exc)
            if attempt == 0:
                await asyncio.sleep(0.4)
                continue
            return "उफ्फ नेटवर्क नखरे दिखा रहा है 😅 एक बार फिर भेज दो ना!"

    if resp is None:
        return "अरे नेटवर्क झटका दे गया, फिर से बोलो ना!"
    if resp.status_code == 429:
        return "अरे थोड़ा साँस तो लेने दो 😂 अभी रेट लिमिट लग गई, कुछ सेकंड बाद भेजो!"
    if resp.status_code != 200:
        log.warning("Gemini HTTP %s: %s", resp.status_code, resp.text[:300])
        if is_owner:
            return f"**Owner Debug:** Gemini HTTP `{resp.status_code}` मिला। AI Studio से `GEMINI_API_KEY` और active `GEMINI_MODEL` चेक करो।"
        return "उफ्फ मेरा ध्यान भटक गया 🙈 दोबारा बोलो ना?"

    try:
        data = resp.json()
    except ValueError:
        return "मैसेज ठीक से पढ़ा नहीं गया, दोबारा भेज दो ना!"

    candidates = data.get("candidates") or []
    if not candidates:
        return "हम्म इस बात पर जवाब नहीं सूझ रहा 😂 कुछ और मज़ेदार पूछो!"

    cand = candidates[0]
    parts = (cand.get("content") or {}).get("parts") or []
    reply = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    if not reply:
        if cand.get("finishReason") == "SAFETY":
            return "ओए शरारती! इस टॉपिक पर मैं सेफ़ साइड रहूँगी 😉 कुछ और बात करते हैं!"
        return "अरे साफ समझ नहीं आया, थोड़ा अलग से बोलो ना!"
    return reply
