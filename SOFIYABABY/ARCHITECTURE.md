# Architecture — ╰┈ᴹᴳᴮ┈➤ ɢꜰ ᴄʜᴀᴛʙᴏᴛ (v4 Multi-AI Edition)

## Overview
**MGB GF Chatbot v4** is an asynchronous, low-latency Telegram bot and FastAPI web service designed for Render deployment. It combines **Multi-AI failover (Gemini, OpenAI/ChatGPT, Grok/xAI)**, **multimodal processing (Photo Vision, Voice STT/TTS)**, **Hindi ↔ English group member memory**, **mini-games**, **Telegram Premium Emoji rendering**, and an **interactive 3D HTML Mini App dashboard (`/hub`)**.

---

## High-Level System Flow

```text
Telegram Users / Groups
        │
        ▼
  polling_loop()  ──(dedicated httpx long-poll client)──►  bot.py (FastAPI + Dispatcher)
                                                               │
        ┌───────────────────┬──────────────────┬───────────────┼───────────────────┐
        ▼                   ▼                  ▼               ▼                   ▼
  rate_limit.py       group_memory.py     media_utils.py   games.py          scheduler.py
  (FloodGuard)       (Hindi↔Eng Match    (Vision Download  (Truth/Dare/     (IST Birthdays,
                      + Auto-Facts)       + edge-tts MP3)   Ship/Roast)      Idle & Backup)
        │                   │                  │
        ▼                   ▼                  ▼
  ai_client.py  (MultiAIRouter: Gemini → OpenAI → Grok + Cooldown & Round-Robin)
        │
        ▼
  database.py   (MongoDB Atlas + Write-Through RAM Cache & Automatic RAM Fallback)
        │
        ▼
  styles.py + emojis.py + buttons.py  ──►  Telegram Bot API (Safe HTML + Fallback Retries)
```

---

## Module Breakdown

| File | Responsibility |
| :--- | :--- |
| `bot.py` | Main entry point: FastAPI server (`/`, `/hub`, `/api/hub/state`, `/api/hub/action`), concurrent Telegram polling loop (`message`, `callback_query`, `chat_member`, `my_chat_member`), owner/group command routing, and HMAC-SHA256 `initData` authentication. |
| `config.py` | Single source of truth for all 50 environment variables, comma-separated multi-key AI pools, runtime tuning constants, and branding links. |
| `ai_client.py` | `MultiAIRouter` managing Gemini, OpenAI (ChatGPT), and Grok (xAI) slots. Handles `429` rate limits, `402`/`insufficient_quota` credit exhaustion, `401`/`403` auth errors, `fallback` or `round_robin` routing, Photo Vision, Voice STT, and short auto-fact extraction. |
| `database.py` | `BotStore` backed by MongoDB Atlas with zero-latency write-through RAM caching and automatic in-memory fallback. Stores auth users, moods, DM history, global settings, custom Premium Emojis, stickers, group member profiles, rolling group logs, birthdays, streaks, and notes. |
| `group_memory.py` | Devanagari Hindi ↔ English phonetic name matcher (`मानव` ↔ `Manav`), presence/info intent detection, zero-cost regex auto-fact extractor, birthday parser (`DD-MM`), fun activity titles, and anti-hallucination context builder. |
| `media_utils.py` | Telegram file downloader with max-byte guard (`MAX_MEDIA_BYTES`), `edge-tts` MP3 audio synthesis (`sendAudio`, no `ffmpeg` needed), and zero-API-cost emoji reaction selector (`setMessageReaction`). |
| `rate_limit.py` | `FloodGuard` sliding-window limiter applying per-user cooldowns, per-user/minute caps, and per-group/minute caps to protect AI API credits (owner bypassed). |
| `games.py` | Mini-games (`/ship`, `/roast`, `/truth`, `/dare`, `/top`, `/bond`) with offline fallback banks when AI providers are unavailable. |
| `scheduler.py` | Background IST-aware loop checking daily birthday wishes, optional daytime idle group icebreakers, and secret-free JSON backups to `LOGGER_ID`. |
| `web_hub.py` | Self-contained 3D glowing dark HTML/CSS Mini App served at `/hub`, showing public URL buttons to all users and live owner controls verified server-side via Telegram WebApp `initData`. |
| `styles.py` | Unicode small-caps branding, safe Markdown-to-Telegram-HTML escaping/conversion, tag-safe chunking, and stylish `/start` welcome card. |
| `buttons.py` | 4-slot native Bot API button style cycler (`primary`, `success`, `danger`, default/dark) with automatic fallback. Enforces HTML URL/`HTML Hub` buttons strictly on `/start` only. |
| `emojis.py` | UTF-16 entity extractor (`/emojiid`, `/setemoji`) and HTML-safe `<tg-emoji>` upgrader that skips `<code>`/`<pre>` blocks and reverts cleanly to standard emojis on Telegram rejection. |

---

## Key Architectural Guarantees

1. **Privacy Isolation:** Private DM history (`history`) and group chat logs (`group_logs`) are stored and queried separately so DM content never leaks into group responses.
2. **Low-Latency Concurrency:** Outgoing Bot API/AI calls share a keep-alive `httpx.AsyncClient` pool, completely separate from the long-polling `getUpdates` client. Updates run asynchronously with per-chat locks and `update_id` deduplication.
3. **Graceful Degradation:** Automatic fallbacks exist at every layer — MongoDB → RAM, Multi-AI key failover → offline game banks, native button `style` → plain inline buttons, `<tg-emoji>` → standard Unicode emoji, and HTML → plain text.
4. **Security:** Secret tokens and API keys are loaded strictly from environment variables, masked in `/ai` reports (`***last4`), excluded from JSON backups, and `/api/hub/*` routes require HMAC-SHA256 `initData` verification matching `OWNER_ID`.

---

## Deployment Notes (Render Web Service)
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn bot:app --host 0.0.0.0 --port $PORT`
- **Health Check Route:** `GET /` (returns bot status, storage mode, active providers, and `/hub` URL).
