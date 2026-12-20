<div align="center">

# ✨ ╰┈ᴹᴳᴮ┈➤ ɢꜰ ᴄʜᴀᴛʙᴏᴛ v3 ✨

**Fast Gemini AI Girlfriend Telegram Bot — Group Member Memory, Funny Banter, `/start`-Only HTML URL Buttons & Telegram Premium Emojis**

[![Deploy on Render](https://img.shields.io/badge/Deploy-Render-46E3B7?style=for-the-badge&logo=render&logoColor=000)](https://render.com)
[![Powered by Gemini](https://img.shields.io/badge/AI-Gemini%20API-4285F4?style=for-the-badge&logo=google&logoColor=fff)](https://aistudio.google.com)
[![Telegram Bot](https://img.shields.io/badge/Telegram-Bot%20API-26A5E4?style=for-the-badge&logo=telegram&logoColor=fff)](https://t.me/mgb_coder_96)

</div>

---

## 🌟 v3 Features

- **Group Member Memory (`group_memory.py` + MongoDB/RAM Cache):** Remembers active speakers' names, `@usernames`, roles/statuses (`owner`, `admin`, `member`, `left`, `kicked`), recent messages, and custom notes — plus syncs group admins via `getChatAdministrators` and tracks real-time joins/leaves via `chat_member` updates.
- **Hindi ↔ English Smart Name Matching:** Asking **`मानव क्या करता है?`** or **`मानव ग्रुप में है या नहीं?`** automatically matches Telegram profiles saved in English (like `Manav` or `@manav_99`), verifies live membership via `getChatMember`, and answers in a **funny girlfriend style** without inventing fake facts.
- **Funny Normal Group Chatting & Q&A:** Tracks the group's rolling chat log (`group_logs`) separately from private DMs so private DM history never leaks into groups.
- **Smart Auto-Reply (Zero Spam):** Quietly remembers everyday group messages and automatically jumps in on member questions, presence checks, or calls to the bot (toggle anytime with `/autoreply on|off`).
- **Ultra-Fast Replies + `/start`-Only HTML URL Buttons + Premium Emojis:** Keeps all v2 features intact (`emojis.py`, `/hub` Mini App, keep-alive HTTP client pool, write-through RAM cache).

---

## ⚠️ Important Telegram Group Setup

1. Open **`@BotFather` → `/mybots` → Your Bot → Bot Settings → Group Privacy → Turn off** (OR make the bot a **Group Admin**).
2. Making the bot **Admin** also enables real-time `chat_member` updates for instant join/leave tracking.
3. *(Telegram Bot API limitation: bots generally cannot list completely silent non-admin members who never spoke after the bot joined.)*

---

## 📂 Files

| File | Purpose |
| :--- | :--- |
| `bot.py` | FastAPI (`/` & `/hub`) + fast concurrent polling (`message`, `callback_query`, `chat_member`, `my_chat_member`) |
| `group_memory.py` | Hindi/Devanagari ↔ English phonetic name matcher, auto-reply trigger & context builder |
| `database.py` | MongoDB Atlas + write-through RAM cache for DM, Premium Emojis, `group_members` & `group_logs` |
| `ai_client.py` | Low-latency Gemini client with funny GF group banter & anti-hallucination rules |
| `config.py` | Single source of truth for env vars & links |
| `buttons.py` | `/start`-only HTML URL/Hub buttons & `/mood`-only buttons |
| `emojis.py` | UTF-16 Telegram Premium Emoji extractor & safe HTML upgrader |
| `styles.py` | Stylish Unicode small-caps, safe HTML converter & `/start` card |
| `web_hub.py` | Custom HTML/CSS 3D glowing URL button Mini App page (`/hub`) |
| `requirements.txt`, `Procfile`, `render.yaml`, `.env.example` | Ready for Render Web Service deployment |

---

## 🎮 Commands

- `/start` — Stylish card + Mood, HTML Hub & URL buttons (**ONLY place URL buttons show**)
- `/mood` — Mood switcher buttons only (no URL/HTML buttons)
- `/members` — List remembered group members (active & left/removed)
- `/member <name>` — Live status check, note & recent chats of one member
- `/note <name> <fact>` — Save a fun fact/note (or reply to a member with `/note <fact>`)
- `/autoreply on|off` — Group auto-reply toggle (admin/owner)
- `/forgetgroup [all]` — Clear group chat log (`all` also clears member list)
- `/ask <question>` • `/help` • `/reset`
- **Owner:** `/auth <id>`, `/unauth <id>`, `/public on|off`, `/emojiid`, `/setemoji`, `/emojis`, `/clearemoji`, `/stats`

---

<div align="center">

**Built with Gemini • Owner: [@MGB_NOT_FREE_1](https://t.me/MGB_NOT_FREE_1) • [Updates](https://t.me/mgb_coder_96) • [Support](https://t.me/DEVIL_HOUSE_WELLCOM)**

</div>
