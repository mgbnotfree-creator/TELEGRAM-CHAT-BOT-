"""Multi-AI Router & Credit-Limit Guard: Gemini + OpenAI (ChatGPT) + Grok (xAI).

Supports:
  - Single or comma-separated backup keys per provider
  - Fallback priority OR round-robin load balancing across healthy providers
  - Automatic cooldown detection for 429 rate limits, 402/insufficient_quota
    credit exhaustion, 401/403 invalid keys, WAF/Cloudflare blocks, and 5xx/timeouts
  - Text, Photo Vision (Gemini inline_data / OpenAI & Grok image_url),
    Voice Audio STT (Gemini inline_data / OpenAI Whisper), and Auto-Fact extraction
"""

import asyncio
import base64
import logging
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
    "8. You are chatting inside a Telegram group with multiple friends. Keep casual talk and normal questions "
    "FUNNY, witty, playful, and lightly teasing — like the funniest girlfriend in the group!\n"
    "9. Rely strictly on the [GROUP MEMORY] section below for member names, presence status (active/admin/owner/left/removed), "
    "manual notes, auto-learned facts, birthdays, and recent messages.\n"
    "10. If someone asks 'X क्या करता है?' or 'X कैसा है?', answer accurately with a funny playful twist using saved notes/facts/messages. "
    "If nothing is known yet, NEVER invent fake professions — joke playfully (e.g. 'शायद कोने में चुपचाप चाय पी रहा है 😂').\n"
    "11. If someone asks 'X ग्रुप में है या नहीं?', state the exact live/saved status honestly in a funny line. "
    "If X is NOT in the member directory, jokingly admit you haven't seen X speak yet!\n"
)

MOOD_PROMPTS: Dict[str, str] = {
    "masti": (
        "You are a super fun, witty, mischievous, energetic girlfriend who loves maza, masti, "
        "light teasing, cute drama, and laughing together. Keep banter natural and snappy!\n" + BASE_RULES
    ),
    "sweet": (
        "You are a warm, caring, affectionate, attentive girlfriend who makes your partner smile "
        "and feel supported, while staying witty and smart.\n" + BASE_RULES
    ),
    "flirty": (
        "You are a charming, cheeky, playfully flirty girlfriend (sweet & classy, never explicit). "
        "Mix cute compliments, light teasing, and real smart answers.\n" + BASE_RULES
    ),
    "shayari": (
        "You are a soft, romantic girlfriend who occasionally drops 1-2 fresh short lines of "
        "shayari when it fits the mood, while keeping answers clear and natural.\n" + BASE_RULES
    ),
}

VALID_MOODS = tuple(MOOD_PROMPTS.keys())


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
        contents.append({"role": "user", "parts": [{"text": (user_text or "Hi").strip() or "Hi"}]})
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
    """Routes AI requests across Gemini, OpenAI (ChatGPT) & Grok with smart failover."""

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
            for idx, k in enumerate(keys, start=1):
                self.slots.append(
                    ProviderSlot(
                        provider=prov,
                        api_key=k.strip(),
                        model=model.strip(),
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

    def _compose_system(self, mood: str, is_group: bool, group_context: str) -> str:
        system_text = MOOD_PROMPTS.get(mood, MOOD_PROMPTS["masti"])
        if is_group:
            system_text += GROUP_EXTRA_RULES
            if group_context:
                system_text += f"\n[GROUP MEMORY]\n{group_context}\n"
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
                    return "ओए शरारती! इस टॉपिक पर मैं सेफ़ साइड रहूँगी 😉 कुछ और मज़ेदार बात करते हैं!", None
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
        try:
            resp = await client.post(url, headers=headers, json=payload, timeout=config.AI_TIMEOUT_SEC)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            return None, ("timeout", str(exc), 15)

        if resp.status_code == 400 and "max_completion_tokens" in (resp.text or "").lower():
            payload.pop("max_tokens", None)
            payload["max_completion_tokens"] = max_tokens or config.MAX_OUTPUT_TOKENS
            try:
                resp = await client.post(url, headers=headers, json=payload, timeout=config.AI_TIMEOUT_SEC)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                return None, ("timeout", str(exc), 15)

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
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):
            text = "".join(p.get("text", "") for p in content if isinstance(p, dict)).strip()
        else:
            text = (content or "").strip()
        if not text:
            return None, ("empty", "Empty message content", 15)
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
        """Generate text with automatic Gemini -> OpenAI -> Grok failover."""
        is_owner = bool(config.OWNER_ID and user_id == config.OWNER_ID)
        if not self.slots:
            if is_owner:
                return (
                    "**Owner Setup Missing:** `GEMINI_API_KEY`+`GEMINI_MODEL`, "
                    "`OPENAI_API_KEY`+`OPENAI_MODEL`, ya `GROK_API_KEY`+`GROK_MODEL` mein se kam se kam ek set karo.",
                    "none",
                )
            return "अभी थोड़ा AI सेटअप बाकी है जान, थोड़ी देर में मस्ती करते हैं 😉", "none"

        system_text = system_override or self._compose_system(mood, is_group, group_context)
        candidates = self._ordered_candidates()
        if not candidates:
            if is_owner and self._should_show_owner_debug():
                return (
                    "**All AI Providers Cooling Down:** Sabhi API keys cooldown par hain — "
                    "`/ai` se status dekho ya `/resetai` chalao.",
                    "exhausted",
                )
            return "अरे अभी थोड़ा ज़्यादा भीड़ है, 1 मिनट रुककर फिर मैसेज भेजो ना! 😅", "exhausted"

        for slot in candidates:
            t0 = time.monotonic()
            if slot.provider == "gemini":
                text, err = await self._call_gemini_text_or_media(
                    client, slot, system_text, history, user_text,
                    max_tokens=max_tokens, temperature=0.92 if is_group else 0.9,
                )
            else:
                text, err = await self._call_openai_compat(
                    client, slot, system_text, history, user_text,
                    max_tokens=max_tokens, temperature=0.92 if is_group else 0.9,
                )
            lat = int((time.monotonic() - t0) * 1000)

            if text is not None:
                slot.record_success(lat)
                return text, slot.slot_id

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
        return "उफ्फ मेरा नेटवर्क थोड़ा नखरे दिखा रहा है 😅 बस एक पल बाद दोबारा बोलो ना!", "failed"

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
        """Photo Vision with automatic failover across Gemini -> OpenAI -> Grok."""
        system_text = self._compose_system(mood, is_group, "")
        prompt = (
            "User sent this photo. React naturally like a fun, observant, sweet girlfriend — "
            "notice real details in the image, give a cute compliment or light playful joke. Keep it 2-3 lively lines."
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
                )
            lat = int((time.monotonic() - t0) * 1000)
            if text is not None:
                slot.record_success(lat)
                return text, slot.slot_id
            reason, emsg, cd = err or ("error", "Vision error", 20)
            should_alert = slot.record_failure(reason, emsg, cd)
            log.warning("Vision failover %s (%s): %s", slot.slot_id, reason, emsg)
            if should_alert and alert_cb is not None:
                asyncio.create_task(alert_cb(slot.slot_id, reason, emsg, cd))

        return "वाह फोटो अच्छी लग रही है, पर अभी मेरी आँखें थोड़ा धुंधली हो गई हैं 😅 थोड़ा लिख के बताओ क्या है इसमें?", "failed"

    async def transcribe_audio(
        self,
        client: httpx.AsyncClient,
        audio_bytes: bytes,
        audio_mime: str,
        filename: str = "voice.ogg",
    ) -> Tuple[Optional[str], str]:
        """Transcribe Telegram voice/audio via Gemini inline audio or OpenAI Whisper."""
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
                        txt = (resp.json().get("text") or "").strip()
                        if txt:
                            slot.record_success(int((time.monotonic() - t0) * 1000))
                            return txt, slot.slot_id
                    else:
                        reason, cd = _classify_error(resp.status_code, resp.text, dict(resp.headers))
                        # Proxy endpoints that don't support Whisper shouldn't cooldown the text chat slot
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
