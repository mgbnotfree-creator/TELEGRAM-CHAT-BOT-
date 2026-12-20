"""Interactive 3D glowing HTML Hub & Owner Control Dashboard (/hub Mini App).

Public visitors see the glowing 3D HTML URL buttons (zero duplicate links).
The bot Owner (verified server-side via Telegram WebApp initData HMAC-SHA256)
unlocks live controls for Multi-AI health, Public Mode, Group Auto-Reply/Reactions,
Member Notes/Facts/Birthdays, and instant JSON Backup.
"""

import html
import config


def render_hub_html(bot_username: str = "") -> str:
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
  <title>{safe_name} — 3D Control Hub</title>
  <script src="https://telegram.org/js/telegram-web-app.js"></script>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      min-height: 100vh;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background:
        radial-gradient(circle at 15% 15%, rgba(255, 62, 138, 0.25), transparent 45%),
        radial-gradient(circle at 85% 80%, rgba(0, 212, 255, 0.24), transparent 48%),
        linear-gradient(160deg, #05060c 0%, #0d1022 55%, #07070d 100%);
      color: #f4f6ff;
      display: flex;
      justify-content: center;
      padding: 18px 14px 40px;
    }}
    .wrap {{ width: 100%; max-width: 460px; display: flex; flex-direction: column; gap: 16px; }}
    .card {{
      background: rgba(16, 19, 36, 0.88);
      border: 1px solid rgba(255, 255, 255, 0.14);
      border-radius: 22px;
      padding: 20px 18px;
      box-shadow: 0 22px 55px rgba(0, 0, 0, 0.65), inset 0 1px 0 rgba(255, 255, 255, 0.15);
      backdrop-filter: blur(14px);
    }}
    .badge {{
      display: inline-block; padding: 4px 11px; border-radius: 999px;
      font-size: 11px; font-weight: 700; letter-spacing: 0.9px; text-transform: uppercase;
      color: #7eeeff; background: rgba(0, 212, 255, 0.12); border: 1px solid rgba(0, 212, 255, 0.35);
      margin-bottom: 10px;
    }}
    h1 {{
      font-size: 22px; font-weight: 800; letter-spacing: 0.3px;
      background: linear-gradient(90deg, #ff7eb9, #ffd670, #70d6ff);
      -webkit-background-clip: text; background-clip: text; color: transparent;
      margin-bottom: 6px;
    }}
    h2 {{ font-size: 15px; font-weight: 800; letter-spacing: 0.3px; color: #dbe4ff; margin-bottom: 10px; }}
    .sub {{ font-size: 13px; color: #b5bdd8; line-height: 1.45; margin-bottom: 16px; }}
    .stack {{ display: flex; flex-direction: column; gap: 11px; }}
    .btn {{
      text-decoration: none; display: flex; align-items: center; gap: 12px;
      padding: 13px 15px; border-radius: 14px; color: #fff; font-weight: 700;
      cursor: pointer; border: none; width: 100%; text-align: left; font-size: 14px;
      transition: transform 0.12s ease, filter 0.16s ease;
    }}
    .btn:active {{ transform: translateY(2px) scale(0.99); }}
    .btn:hover {{ filter: brightness(1.08); }}
    .btn .icon {{ font-size: 19px; width: 26px; text-align: center; }}
    .btn .label {{ flex: 1; display: flex; flex-direction: column; line-height: 1.25; }}
    .btn .label small {{ font-size: 11px; font-weight: 500; opacity: 0.86; }}
    .btn-obsidian {{
      background: linear-gradient(145deg, #1b1e2e, #0a0b12);
      border: 1px solid rgba(0, 229, 255, 0.55);
      box-shadow: 0 5px 0 #05060b, 0 0 20px rgba(0, 229, 255, 0.2);
    }}
    .btn-rose {{
      background: linear-gradient(135deg, #ff3e8a, #9e1f6e);
      border: 1px solid rgba(255, 178, 214, 0.55);
      box-shadow: 0 5px 0 #5b0f3f, 0 8px 22px rgba(255, 62, 138, 0.28);
    }}
    .btn-gold {{
      background: linear-gradient(135deg, #ffb703, #e85d04);
      border: 1px solid rgba(255, 232, 158, 0.65);
      box-shadow: 0 5px 0 #7f2d00, 0 8px 22px rgba(255, 165, 0, 0.25);
    }}
    .btn-emerald {{
      background: linear-gradient(135deg, #00b894, #0077b6);
      border: 1px solid rgba(132, 255, 226, 0.5);
      box-shadow: 0 5px 0 #004457, 0 8px 22px rgba(0, 184, 148, 0.25);
    }}
    .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px; margin-bottom: 10px; }}
    .stat {{
      background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.09);
      border-radius: 12px; padding: 10px 11px;
    }}
    .stat .k {{ font-size: 11px; color: #9ea8c9; text-transform: uppercase; letter-spacing: 0.5px; }}
    .stat .v {{ font-size: 16px; font-weight: 800; color: #ffffff; margin-top: 2px; }}
    .pill {{
      display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700;
    }}
    .pill-ok {{ background: rgba(0, 200, 150, 0.2); color: #5ef2c8; }}
    .pill-warn {{ background: rgba(255, 179, 0, 0.2); color: #ffd470; }}
    .pill-err {{ background: rgba(255, 62, 138, 0.2); color: #ff8fb8; }}
    .row {{
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
      padding: 8px 10px; border-radius: 11px; background: rgba(255,255,255,0.04);
      border: 1px solid rgba(255,255,255,0.07); margin-bottom: 7px; font-size: 12.5px;
    }}
    select, input {{
      width: 100%; background: #0c0f1f; color: #fff; border: 1px solid rgba(255,255,255,0.18);
      border-radius: 10px; padding: 9px 11px; font-size: 13px; margin-bottom: 8px;
    }}
    .mini-btn {{
      padding: 7px 11px; border-radius: 9px; border: 1px solid rgba(255,255,255,0.2);
      background: #1d2342; color: #fff; font-weight: 700; font-size: 12px; cursor: pointer;
    }}
    .mini-btn.active {{ background: #00a884; border-color: #6dfad8; }}
    .toast {{
      position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%);
      background: #121833; border: 1px solid #00e5ff; color: #fff; padding: 9px 16px;
      border-radius: 999px; font-size: 12.5px; font-weight: 700; display: none; z-index: 99;
      box-shadow: 0 10px 30px rgba(0,0,0,0.6);
    }}
    .hidden {{ display: none; }}
    .footer {{ text-align: center; font-size: 11.5px; color: #8890ad; }}
  </style>
</head>
<body>
  <div class="wrap">
    <!-- PUBLIC 3D HTML URL BUTTONS -->
    <section class="card">
      <span class="badge">● Online • v4 Multi-AI Hub</span>
      <h1>{safe_name}</h1>
      <p class="sub" id="greeting">Hey! Neeche diye gaye glowing 3D HTML buttons se seedha connect karo.</p>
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
    </section>

    <!-- OWNER-ONLY LIVE DASHBOARD (verified via Telegram WebApp initData HMAC-SHA256) -->
    <section class="card hidden" id="adminPanel">
      <span class="badge">🛡️ Owner Live Dashboard</span>
      <h2>Bot &amp; Multi-AI Health</h2>
      <div class="grid2" id="statsGrid"></div>
      <div id="aiList"></div>
      <div class="grid2" style="margin-top:8px;">
        <button class="mini-btn" id="btnPublic">Public: ...</button>
        <button class="mini-btn" id="btnResetAI">🔄 Reset AI Cooldowns</button>
      </div>
      <button class="mini-btn" id="btnBackup" style="width:100%; margin-bottom:14px;">💾 Send JSON Backup to Logger</button>

      <h2>Group Controls &amp; Memory</h2>
      <select id="groupSelect"></select>
      <div class="grid2">
        <button class="mini-btn" id="btnAutoReply">Auto-Reply: ...</button>
        <button class="mini-btn" id="btnReactions">Reactions: ...</button>
      </div>
      <div id="memberList" style="margin-top:8px;"></div>
    </section>

    <div class="footer">MGB GF Chatbot v4 • Powered by Gemini + OpenAI + Grok</div>
  </div>
  <div class="toast" id="toast"></div>

  <script>
    (function () {{
      var tg = window.Telegram && window.Telegram.WebApp;
      var initData = "";
      if (tg) {{
        tg.ready();
        tg.expand();
        initData = tg.initData || "";
        var user = tg.initDataUnsafe && tg.initDataUnsafe.user;
        if (user && user.first_name) {{
          document.getElementById("greeting").textContent =
            "Hey " + user.first_name + "! Neeche diye gaye glowing 3D HTML buttons se seedha connect karo.";
        }}
      }}

      function showToast(msg) {{
        var t = document.getElementById("toast");
        t.textContent = msg;
        t.style.display = "block";
        setTimeout(function () {{ t.style.display = "none"; }}, 2400);
      }}

      function el(tag, cls, txt) {{
        var node = document.createElement(tag);
        if (cls) node.className = cls;
        if (txt !== undefined && txt !== null) node.textContent = txt;
        return node;
      }}

      if (!initData) return;

      var state = null;
      var selectedGroupId = null;

      function apiCall(path, body) {{
        return fetch(path, {{
          method: body ? "POST" : "GET",
          headers: {{
            "Content-Type": "application/json",
            "X-Telegram-Init-Data": initData
          }},
          body: body ? JSON.stringify(body) : undefined
        }}).then(function (r) {{
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        }});
      }}

      function renderStats() {{
        var sg = document.getElementById("statsGrid");
        sg.innerHTML = "";
        var items = [
          ["Storage", state.storage],
          ["Groups", String(state.groups.length)],
          ["Tracked Members", String(state.stats.group_members)],
          ["Premium Emojis", String(state.stats.emojis)]
        ];
        items.forEach(function (pair) {{
          var d = el("div", "stat");
          d.appendChild(el("div", "k", pair[0]));
          d.appendChild(el("div", "v", pair[1]));
          sg.appendChild(d);
        }});

        var al = document.getElementById("aiList");
        al.innerHTML = "";
        if (!state.ai_providers.length) {{
          al.appendChild(el("div", "row", "No AI keys configured yet."));
        }} else {{
          state.ai_providers.forEach(function (p) {{
            var row = el("div", "row");
            var left = el("div");
            left.appendChild(el("strong", "", p.slot.toUpperCase() + " (" + p.model + ") "));
            left.appendChild(el("small", "", p.key_masked + " • ok:" + p.ok + " err:" + p.err));
            var badgeCls = p.status === "healthy" ? "pill pill-ok" : (p.status === "rate_limit" ? "pill pill-warn" : "pill pill-err");
            var txt = p.cooldown_sec > 0 ? p.status + " (" + p.cooldown_sec + "s)" : "LIVE";
            row.appendChild(left);
            row.appendChild(el("span", badgeCls, txt));
            al.appendChild(row);
          }});
        }}

        var bp = document.getElementById("btnPublic");
        bp.textContent = "Public Mode: " + (state.public_mode ? "ON" : "OFF");
        bp.className = "mini-btn" + (state.public_mode ? " active" : "");
      }}

      function renderGroups() {{
        var sel = document.getElementById("groupSelect");
        sel.innerHTML = "";
        if (!state.groups.length) {{
          var opt = document.createElement("option");
          opt.textContent = "No groups tracked yet";
          sel.appendChild(opt);
          document.getElementById("memberList").innerHTML = "";
          return;
        }}
        if (!selectedGroupId) selectedGroupId = String(state.groups[0].chat_id);
        state.groups.forEach(function (g) {{
          var opt = document.createElement("option");
          opt.value = String(g.chat_id);
          opt.textContent = (g.title || ("Group " + g.chat_id)) + " (" + g.member_count + ")";
          if (String(g.chat_id) === selectedGroupId) opt.selected = true;
          sel.appendChild(opt);
        }});

        var grp = state.groups.find(function (g) {{ return String(g.chat_id) === selectedGroupId; }}) || state.groups[0];
        var bar = document.getElementById("btnAutoReply");
        bar.textContent = "Auto-Reply: " + (grp.auto_reply ? "ON" : "OFF");
        bar.className = "mini-btn" + (grp.auto_reply ? " active" : "");
        var bre = document.getElementById("btnReactions");
        bre.textContent = "Reactions: " + (grp.reactions ? "ON" : "OFF");
        bre.className = "mini-btn" + (grp.reactions ? " active" : "");

        var ml = document.getElementById("memberList");
        ml.innerHTML = "";
        var mems = (state.group_members[String(grp.chat_id)] || []).slice(0, 15);
        mems.forEach(function (m) {{
          var r = el("div", "row");
          var info = el("div");
          var line1 = (m.full_name || "Member") + (m.username ? " @" + m.username : "");
          info.appendChild(el("strong", "", line1));
          var details = "msgs:" + m.msg_count + " • " + (m.status || "member");
          if (m.birthday) details += " • 🎂" + m.birthday;
          if (m.note) details += " • " + m.note;
          if (m.facts && m.facts.length) details += " • " + m.facts.slice(-2).join(", ");
          var sm = el("div", "", details);
          sm.style.fontSize = "11px";
          sm.style.color = "#aeb7d4";
          info.appendChild(sm);
          r.appendChild(info);
          ml.appendChild(r);
        }});
      }}

      function loadState() {{
        apiCall("/api/hub/state").then(function (data) {{
          state = data;
          document.getElementById("adminPanel").classList.remove("hidden");
          renderStats();
          renderGroups();
        }}).catch(function () {{
          // Non-owner or invalid initData -> silently keep public 3D buttons only
        }});
      }}

      document.getElementById("groupSelect").onchange = function (e) {{
        selectedGroupId = e.target.value;
        renderGroups();
      }};
      document.getElementById("btnPublic").onclick = function () {{
        apiCall("/api/hub/action", {{ action: "toggle_public" }}).then(function (d) {{
          showToast(d.message); loadState();
        }});
      }};
      document.getElementById("btnResetAI").onclick = function () {{
        apiCall("/api/hub/action", {{ action: "reset_ai" }}).then(function (d) {{
          showToast(d.message); loadState();
        }});
      }};
      document.getElementById("btnBackup").onclick = function () {{
        apiCall("/api/hub/action", {{ action: "backup" }}).then(function (d) {{
          showToast(d.message);
        }});
      }};
      document.getElementById("btnAutoReply").onclick = function () {{
        if (!selectedGroupId) return;
        apiCall("/api/hub/action", {{ action: "toggle_autoreply", chat_id: Number(selectedGroupId) }}).then(function (d) {{
          showToast(d.message); loadState();
        }});
      }};
      document.getElementById("btnReactions").onclick = function () {{
        if (!selectedGroupId) return;
        apiCall("/api/hub/action", {{ action: "toggle_reactions", chat_id: Number(selectedGroupId) }}).then(function (d) {{
          showToast(d.message); loadState();
        }});
      }};

      loadState();
    }})();
  </script>
</body>
</html>"""
