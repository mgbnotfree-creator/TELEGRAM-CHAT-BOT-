<div align="center">

<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:ff3e8a,50:7928ca,100:00d4ff&height=205&section=header&text=%E2%95%B0%E2%94%88%E1%B4%B9%E1%B4%B3%E1%B4%AE%E2%94%88%E2%9E%A4%20GF%20CHATBOT&fontSize=38&fontColor=ffffff&fontAlignY=38&desc=v4%20Multi-AI%20%E2%80%A2%20Gemini%20%2B%20ChatGPT%20%2B%20Grok%20%E2%80%A2%203D%20Dashboard&descAlignY=60&descSize=16" alt="MGB GF Chatbot v4 Banner" />

<p>
  <a href="https://render.com"><img src="https://img.shields.io/badge/DEPLOY%20ON-RENDER-00C896?style=for-the-badge&logo=render&logoColor=000000" alt="Deploy on Render" /></a>
  <a href="https://gemini.google.com"><img src="https://img.shields.io/badge/CREDITS-GOOGLE%20GEMINI-7B2CBF?style=for-the-badge&logo=google&logoColor=FFFFFF" alt="Gemini Credit" /></a>
  <a href="https://platform.openai.com"><img src="https://img.shields.io/badge/AI-OPENAI%20CHATGPT-10A37F?style=for-the-badge&logo=openai&logoColor=FFFFFF" alt="OpenAI" /></a>
  <a href="https://console.x.ai"><img src="https://img.shields.io/badge/AI-XAI%20GROK-111111?style=for-the-badge" alt="xAI Grok" /></a>
</p>

<p>
  <a href="https://t.me/MGB_NOT_FREE_1"><img src="https://img.shields.io/badge/OWNER-MGB__NOT__FREE__1-FF3E8A?style=for-the-badge&logo=telegram&logoColor=FFFFFF" alt="Owner" /></a>
  <a href="https://t.me/mgb_coder_96"><img src="https://img.shields.io/badge/UPDATES-CHANNEL-00B4D8?style=for-the-badge&logo=telegram&logoColor=FFFFFF" alt="Updates Channel" /></a>
  <a href="https://t.me/DEVIL_HOUSE_WELLCOM"><img src="https://img.shields.io/badge/SUPPORT-GROUP-FF9F1C?style=for-the-badge&logo=telegram&logoColor=000000" alt="Support Group" /></a>
</p>

</div>

---

## ✨ 𝐯𝟒 𝐌𝐔𝐋𝐓𝐈-𝐀𝐈 𝐅𝐄𝐀𝐓𝐔𝐑𝐄𝐒

- **Multi-AI Credit-Limit Failover (`ai_client.py`):** Seamlessly routes across **Gemini**, **OpenAI (ChatGPT)**, and **Grok (xAI)** — plus comma-separated backup keys inside each variable! Automatic cooldown detection on `429` rate limits, `402` / `insufficient_quota` credit exhaustion, and `401`/`403` invalid keys. Choose `fallback` or `round_robin` routing via `AI_ROUTING_MODE`.
- **Multimodal Vision + Voice + Stickers (`media_utils.py`):** Photo vision across Gemini/OpenAI/Grok, voice/audio transcription (Gemini inline audio / OpenAI Whisper), Hindi/English audio replies via `edge-tts` (`sendAudio` MP3 — zero `ffmpeg` required!), mood stickers (`/setsticker`), and zero-token auto emoji reactions (`setMessageReaction`).
- **Smart Group Memory + Auto-Fact Learning (`group_memory.py`):** Hindi ↔ English name matching (`मानव` ↔ `Manav`), live `getChatMember` presence checks, zero-cost regex + selective AI fact learning, daily streaks, fun titles, birthdays (`/setbday`), and optional daytime idle icebreakers (`scheduler.py`).
- **Group Mini-Games (`games.py`):** `/roast`, `/ship`, `/truth`, `/dare`, `/top`, and `/bond` (with offline fallback lines so games stay fun even if AI APIs hit limits).
- **Interactive 3D `/hub` Control Dashboard (`web_hub.py`):** Public glowing 3D HTML URL buttons for everyone, plus an **Owner-only live panel** (verified server-side with Telegram WebApp `initData` HMAC-SHA256) to monitor AI health, reset cooldowns, toggle public/auto-reply/reactions, view members/facts/birthdays, and trigger JSON backups.
- **Flood Guard & Auto Backup (`rate_limit.py`, `scheduler.py`):** Per-user & per-group rate limits to preserve API credits, plus daily safe JSON backups (never contains secret keys!) to `LOGGER_ID`.
- **Clean UI Rules Preserved:** `/start`-only HTML URL buttons & `HTML Hub`, `/mood`-only buttons, zero buttons on regular chat replies, DM privacy isolation, and UTF-16 Telegram Premium Emojis (`emojis.py`).

---

## 🚀 𝐃𝐄𝐏𝐋𝐎𝐘 𝐎𝐍 𝐑𝐄𝐍𝐃𝐄𝐑

1. Upload the files inside `mgb_gf_chatbot/` to your GitHub repo.
2. **Build Command:** `pip install -r requirements.txt`
3. **Start Command:** `uvicorn bot:app --host 0.0.0.0 --port $PORT`
4. Set `BOT_TOKEN`, `OWNER_ID`, and **any 1, 2, or all 3** AI pairs:
   - `GEMINI_API_KEY` + `GEMINI_MODEL`
   - `OPENAI_API_KEY` + `OPENAI_MODEL`
   - `GROK_API_KEY` + `GROK_MODEL`
   - *(Tip: You can put multiple keys per provider separated by commas, e.g. `key1,key2`.)*
5. Set `PUBLIC_URL` to your `https://<service>.onrender.com` URL to enable the interactive 3D **`HTML Hub`** button inside `/start`.
6. For full group memory, disable **Group Privacy** in `@BotFather` (or make the bot a **Group Admin**).
7. *Note:* On Render free tier, services can sleep when idle; keep an uptime ping active if you rely on IST birthday wishes, idle check-ins, or scheduled 24h backups.

---

## 🎮 𝐂𝐎𝐌𝐌𝐀𝐍𝐃𝐒

- **Chat & Games:** `/start`, `/mood`, `/help`, `/reset`, `/ask`, `/roast`, `/ship`, `/truth`, `/dare`, `/top`, `/bond`
- **Group Memory:** `/members`, `/member <name>`, `/note <name> <fact>`, `/setbday [name] DD-MM`, `/bdays`, `/autoreply on|off`, `/reactions on|off`, `/forgetgroup [all]`
- **Owner Only:** `/ai`, `/resetai`, `/backup`, `/setsticker`, `/delsticker`, `/stickers`, `/auth`, `/unauth`, `/public on|off`, `/emojiid`, `/setemoji`, `/emojis`, `/clearemoji`, `/stats`

---

<div align="center">

<a href="https://gemini.google.com"><img src="https://img.shields.io/badge/BUILT%20WITH-GEMINI%20AI-4E75F6?style=for-the-badge&logo=google&logoColor=FFFFFF" alt="Gemini Credit" /></a>
<a href="https://t.me/MGB_NOT_FREE_1"><img src="https://img.shields.io/badge/OWNER-MGB__NOT__FREE__1-FF3E8A?style=for-the-badge&logo=telegram&logoColor=FFFFFF" alt="Owner" /></a>

<img width="100%" src="https://capsule-render.vercel.app/api?type=waving&color=0:00d4ff,50:7928ca,100:ff3e8a&height=115&section=footer" alt="Footer Wave" />

</div>
