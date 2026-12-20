"""Real custom HTML/CSS 3D glowing URL button Hub served at /hub as a Telegram Mini App."""

import html
import config


def render_hub_html(bot_username: str = "") -> str:
    """Render the self-contained dark glowing HTML URL button Hub page."""
    safe_name = html.escape(config.BOT_NAME)
    safe_owner_handle = html.escape(config.OWNER_HANDLE)
    safe_owner_url = html.escape(config.OWNER_URL, quote=True)
    safe_channel_url = html.escape(config.CHANNEL_URL, quote=True)
    safe_group_url = html.escape(config.GROUP_URL, quote=True)

    bot_btn_html = ""
    if bot_username:
        clean_user = bot_username.lstrip("@")
        safe_bot_url = html.escape(f"https://t.me/{clean_user}", quote=True)
        bot_btn_html = (
            f'<a class="btn btn-emerald" href="{safe_bot_url}" target="_blank" rel="noopener">'
            f'<span class="icon">💬</span>'
            f'<span class="label">Back to Chat<small>@{html.escape(clean_user)}</small></span>'
            f'<span class="arrow">➜</span>'
            f'</a>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_name}</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      min-height: 100vh;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background:
        radial-gradient(circle at 20% 20%, rgba(255, 64, 155, 0.25), transparent 45%),
        radial-gradient(circle at 80% 80%, rgba(0, 212, 255, 0.22), transparent 48%),
        linear-gradient(160deg, #06060d 0%, #0d0f1e 55%, #07070c 100%);
      color: #f6f7ff;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }}
    .card {{
      width: 100%;
      max-width: 420px;
      background: rgba(16, 18, 32, 0.88);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 24px;
      padding: 26px 20px 22px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.16);
      backdrop-filter: blur(14px);
    }}
    .badge {{
      display: inline-block;
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 1px;
      text-transform: uppercase;
      color: #7eeeff;
      background: rgba(0, 212, 255, 0.12);
      border: 1px solid rgba(0, 212, 255, 0.35);
      margin-bottom: 12px;
    }}
    h1 {{
      font-size: 22px;
      font-weight: 800;
      letter-spacing: 0.4px;
      background: linear-gradient(90deg, #ff7eb9, #ffd670, #70d6ff);
      -webkit-background-clip: text;
      background-clip: text;
      color: transparent;
      margin-bottom: 6px;
    }}
    .sub {{
      font-size: 13.5px;
      color: #b7bdd6;
      line-height: 1.5;
      margin-bottom: 20px;
    }}
    .stack {{ display: flex; flex-direction: column; gap: 13px; }}
    .btn {{
      text-decoration: none;
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 14px 16px;
      border-radius: 15px;
      color: #ffffff;
      font-weight: 700;
      letter-spacing: 0.3px;
      transition: transform 0.14s ease, filter 0.18s ease;
    }}
    .btn:active {{ transform: translateY(3px) scale(0.99); }}
    .btn:hover {{ filter: brightness(1.08); }}
    .btn .icon {{ font-size: 20px; width: 28px; text-align: center; }}
    .btn .label {{ flex: 1; display: flex; flex-direction: column; line-height: 1.25; }}
    .btn .label small {{ font-size: 11px; font-weight: 500; opacity: 0.85; }}
    .btn .arrow {{ font-size: 16px; opacity: 0.9; }}
    .btn-obsidian {{
      background: linear-gradient(145deg, #1b1e2e, #0a0b12);
      border: 1px solid rgba(0, 229, 255, 0.55);
      box-shadow: 0 5px 0 #05060b, 0 0 22px rgba(0, 229, 255, 0.25);
    }}
    .btn-rose {{
      background: linear-gradient(135deg, #ff3e8a, #9e1f6e);
      border: 1px solid rgba(255, 178, 214, 0.55);
      box-shadow: 0 5px 0 #5b0f3f, 0 10px 24px rgba(255, 62, 138, 0.32);
    }}
    .btn-gold {{
      background: linear-gradient(135deg, #ffb703, #e85d04);
      border: 1px solid rgba(255, 232, 158, 0.65);
      box-shadow: 0 5px 0 #7f2d00, 0 10px 24px rgba(255, 165, 0, 0.28);
    }}
    .btn-emerald {{
      background: linear-gradient(135deg, #00b894, #0077b6);
      border: 1px solid rgba(132, 255, 226, 0.5);
      box-shadow: 0 5px 0 #004457, 0 10px 24px rgba(0, 184, 148, 0.28);
    }}
    .footer {{
      margin-top: 18px;
      text-align: center;
      font-size: 11.5px;
      color: #8890ad;
    }}
  </style>
</head>
<body>
  <main class="card">
    <span class="badge">● Online HTML Hub</span>
    <h1>{safe_name}</h1>
    <p class="sub" id="greeting">Hey! Neeche diye gaye custom HTML buttons se seedha connect karo.</p>

    <nav class="stack">
      <a class="btn btn-gold" href="{safe_owner_url}" target="_blank" rel="noopener">
        <span class="icon">👑</span>
        <span class="label">Contact Owner<small>{safe_owner_handle}</small></span>
        <span class="arrow">➜</span>
      </a>
      <a class="btn btn-rose" href="{safe_channel_url}" target="_blank" rel="noopener">
        <span class="icon">📢</span>
        <span class="label">Updates Channel<small>Latest bot updates &amp; UI news</small></span>
        <span class="arrow">➜</span>
      </a>
      <a class="btn btn-obsidian" href="{safe_group_url}" target="_blank" rel="noopener">
        <span class="icon">🔥</span>
        <span class="label">Support Group<small>Ask help &amp; chat live</small></span>
        <span class="arrow">➜</span>
      </a>
      {bot_btn_html}
    </nav>

    <div class="footer">Telegram Mini App • Unique Links</div>
  </main>

  <script>
    (function () {{
      if (window.Telegram && window.Telegram.WebApp) {{
        var tg = window.Telegram.WebApp;
        tg.ready();
        tg.expand();
        var user = tg.initDataUnsafe && tg.initDataUnsafe.user;
        if (user && user.first_name) {{
          document.getElementById("greeting").textContent =
            "Hey " + user.first_name + "! Neeche diye gaye custom HTML buttons se seedha connect karo.";
        }}
      }}
    }})();
  </script>
</body>
</html>"""
