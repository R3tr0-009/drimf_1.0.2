import sys
import os
import re
import ast
import json
import time
import sqlite3
import threading
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime

from PyQt6.QtCore import (
    QUrl, Qt, QPoint, QPointF, QRectF, QTimer, QThread,
    pyqtSignal, QPropertyAnimation, QEasingCurve
)
from PyQt6.QtGui import (
    QIcon, QKeySequence, QShortcut, QPainter, QPolygonF, QColor, QPen, QPixmap
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout,
    QHBoxLayout, QGridLayout, QFormLayout, QLineEdit, QPushButton, QComboBox,
    QLabel, QProgressBar, QFileDialog, QDialog, QListWidget, QListWidgetItem,
    QScrollArea, QTextEdit, QTextBrowser, QDockWidget, QMenu, QFrame,
    QGraphicsOpacityEffect, QCheckBox, QTabBar
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor
)

try:
    import psutil
except Exception:
    psutil = None

APP_NAME = "Drimf Browser"
APP_VERSION = "1.0.1"
HOME_URL = "drimf://home"
SEARCH_PREFIX = "drimf://search"
SETTINGS_URL = "drimf://settings"


def resource_path(relative_path: str) -> str:
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


DATA_DIR = os.path.join(os.path.expanduser("~"), ".drimf_browser")
PROFILE_DIR = os.path.join(DATA_DIR, "profile")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
os.makedirs(PROFILE_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)

DB_FILE = os.path.join(DATA_DIR, "drimf_db.sqlite")
BOOKMARKS_FILE = os.path.join(DATA_DIR, "bookmarks.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
DOWNLOADS_FILE = os.path.join(DATA_DIR, "downloads.json")
NOTES_FILE = os.path.join(DATA_DIR, "notes.txt")
SESSION_FILE = os.path.join(DATA_DIR, "session.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
AI_CHAT_FILE = os.path.join(DATA_DIR, "ai_chat.json")
AI_CFG_FILE = os.path.join(DATA_DIR, "ai_config.json")

DEFAULT_SETTINGS = {
    "theme": "initial-d",
    "engine": "drimf",
    "block_ads": True,
    "width": 1340,
    "height": 840,
    "show_bookmarks_bar": False,
    "show_badge": False,
    "show_engine_box": False,
    "show_theme_box": False,
    "toolbar_buttons": {
        "mute": False,
        "ai": False,
        "dyno": False,
        "tools": False,
        "history": False,
        "downloads": False,
    },
}

BLOCKED_DOMAINS = (
    "doubleclick.net", "googlesyndication.com", "adservice.google.com",
    "googletagmanager.com", "mc.yandex.ru/metrika", "top-fwz1.mail.ru",
    "adnxs.com", "criteo.com", "taboola.com", "outbrain.com"
)

THEMES = {
    "dark": {
        "bg": "#0b0b0d", "bar": "#141418", "btn": "#1f1f26", "btn_hover": "#2d2d38",
        "text": "#f4f4f5", "input": "#09090b", "accent": "#6366f1", "border": "#27272a",
        "btn_text": "#f4f4f5",
        "back": "←", "fwd": "→", "reload": "↻", "stop": "✕", "home": "⌂", "newtab": "+",
        "history": "История", "downloads": "Загрузки", "badge": "DRIMF OLED"
    },
    "light": {
        "bg": "#f4f4f5", "bar": "#ffffff", "btn": "#e4e4e7", "btn_hover": "#d4d4d8",
        "text": "#18181b", "input": "#f4f4f5", "accent": "#2563eb", "border": "#d4d4d8",
        "btn_text": "#18181b",
        "back": "←", "fwd": "→", "reload": "↻", "stop": "✕", "home": "⌂", "newtab": "+",
        "history": "История", "downloads": "Загрузки", "badge": "DRIMF LIGHT"
    },
    "initial-d": {
        "bg": "#0a0a0a", "bar": "#111111", "btn": "#f5f5f5", "btn_hover": "#dc2626",
        "text": "#f5f5f5", "input": "#161616", "accent": "#dc2626", "border": "#dc2626",
        "btn_text": "#0a0a0a",
        "back": "◀ Drift", "fwd": "Boost ▶", "reload": "↻ Rev", "stop": "■ Brake",
        "home": "Akina", "newtab": "+Stage", "history": "Заезды", "downloads": "Детали",
        "badge": "DRIMF // INITIAL D"
    }
}


def load_json(path, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if type(default) is type(data):
                    return data
    except Exception:
        pass
    return default


def save_json(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def merge_settings(raw: dict) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_SETTINGS))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if k == "toolbar_buttons" and isinstance(v, dict):
                for bk, bv in v.items():
                    if bk in cfg["toolbar_buttons"]:
                        cfg["toolbar_buttons"][bk] = bool(bv)
            elif k in cfg:
                cfg[k] = v
    if cfg["theme"] not in THEMES:
        cfg["theme"] = "initial-d"
    return cfg


def safe_calc(expr: str) -> str:
    allowed_ops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b if b != 0 else float("nan"),
        ast.FloorDiv: lambda a, b: a // b if b != 0 else float("nan"),
        ast.Mod: lambda a, b: a % b if b != 0 else float("nan"),
        ast.Pow: lambda a, b: a ** b,
    }

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            val = _eval(node.operand)
            return val if isinstance(node.op, ast.UAdd) else -val
        if isinstance(node, ast.BinOp) and type(node.op) in allowed_ops:
            return allowed_ops[type(node.op)](_eval(node.left), _eval(node.right))
        raise ValueError("Unsupported expression")

    try:
        tree = ast.parse(expr.strip(), mode="eval")
        val = _eval(tree)
        if isinstance(val, float) and (val != val):
            return "Деление на ноль"
        return f"{val:g}" if isinstance(val, float) else str(val)
    except Exception:
        return "Ошибка выражения"


class DrimfDB:
    def __init__(self, path: str = DB_FILE):
        self.path = path
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self._migrate_legacy()

    def _init_schema(self):
        with self._lock, self.conn:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS pages (
                    url TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    domain TEXT NOT NULL DEFAULT '',
                    snippet TEXT NOT NULL DEFAULT '',
                    visits INTEGER NOT NULL DEFAULT 1,
                    last_visit TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bookmarks (
                    url TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS kv_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pages_visits ON pages(visits DESC);
            """)

    def _migrate_legacy(self):
        if self.get_state("migrated_v101") == "1":
            return
        for item in load_json(BOOKMARKS_FILE, []):
            if isinstance(item, dict) and item.get("url"):
                self.add_bookmark(item["url"], item.get("title") or item["url"])
        for item in reversed(load_json(HISTORY_FILE, [])):
            if isinstance(item, dict) and item.get("url"):
                self.index_page(item["url"], item.get("title") or item["url"], "")
        self.set_state("migrated_v101", "1")

    def get_state(self, key: str, default=None):
        with self._lock:
            row = self.conn.execute("SELECT value FROM kv_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default

    def set_state(self, key: str, value: str):
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO kv_state(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def index_page(self, url: str, title: str = "", snippet: str = ""):
        if not url.startswith(("http://", "https://", "drimf://")):
            return
        domain = urllib.parse.urlparse(url).netloc or "drimf"
        now = datetime.now().strftime("%d.%m %H:%M")
        with self._lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO pages(url, title, domain, snippet, visits, last_visit)
                VALUES(?, ?, ?, ?, 1, ?)
                ON CONFLICT(url) DO UPDATE SET
                    title = CASE WHEN excluded.title != '' THEN excluded.title ELSE pages.title END,
                    snippet = CASE WHEN excluded.snippet != '' THEN excluded.snippet ELSE pages.snippet END,
                    visits = pages.visits + 1,
                    last_visit = excluded.last_visit
                """,
                (url, title[:200], domain, snippet[:600], now),
            )

    def add_bookmark(self, url: str, title: str = "", tags: str = ""):
        now = datetime.now().strftime("%d.%m %H:%M")
        with self._lock, self.conn:
            self.conn.execute(
                """
                INSERT INTO bookmarks(url, title, tags, created_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET title = excluded.title, tags = excluded.tags
                """,
                (url, (title or url)[:120], tags, now),
            )

    def remove_bookmark(self, url: str):
        with self._lock, self.conn:
            self.conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,))

    def is_bookmarked(self, url: str) -> bool:
        with self._lock:
            return self.conn.execute("SELECT 1 FROM bookmarks WHERE url = ?", (url,)).fetchone() is not None

    def list_bookmarks(self, limit: int = 50) -> list:
        with self._lock:
            rows = self.conn.execute(
                "SELECT url, title, tags, created_at FROM bookmarks ORDER BY rowid DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def list_history(self, limit: int = 250) -> list:
        with self._lock:
            rows = self.conn.execute(
                "SELECT url, title, domain, visits, last_visit FROM pages ORDER BY last_visit DESC, visits DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_history(self):
        with self._lock, self.conn:
            self.conn.execute("DELETE FROM pages")

    def search(self, query: str, limit: int = 30) -> list:
        q = (query or "").strip().lower()
        with self._lock:
            if not q:
                rows = self.conn.execute(
                    "SELECT url, title, domain, snippet, visits, last_visit, 0 AS is_bookmark "
                    "FROM pages ORDER BY visits DESC, rowid DESC LIMIT ?",
                    (limit,),
                ).fetchall()
                return [dict(r) for r in rows]
            like = f"%{q}%"
            rows = self.conn.execute(
                """
                SELECT
                    p.url AS url,
                    COALESCE(NULLIF(b.title, ''), NULLIF(p.title, ''), p.url) AS title,
                    p.domain AS domain,
                    p.snippet AS snippet,
                    p.visits AS visits,
                    p.last_visit AS last_visit,
                    CASE WHEN b.url IS NOT NULL THEN 1 ELSE 0 END AS is_bookmark
                FROM pages p
                LEFT JOIN bookmarks b ON b.url = p.url
                WHERE lower(p.title) LIKE ? OR lower(p.url) LIKE ? OR lower(p.snippet) LIKE ? OR lower(b.tags) LIKE ?
                ORDER BY is_bookmark DESC, p.visits DESC, p.rowid DESC
                LIMIT ?
                """,
                (like, like, like, like, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def close(self):
        try:
            with self._lock:
                self.conn.close()
        except Exception:
            pass


class DrimfInterceptor(QWebEngineUrlRequestInterceptor):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.block_ads = True

    def interceptRequest(self, info):
        if not self.block_ads:
            return
        url = info.requestUrl().toString().lower()
        if any(domain in url for domain in BLOCKED_DOMAINS):
            info.block(True)


def build_ae86_hero_svg(accent: str) -> str:
    return f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 175" width="520" height="175">
      <defs>
        <linearGradient id="panda" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#ffffff"/>
          <stop offset="56%" stop-color="#f3f4f6"/>
          <stop offset="58%" stop-color="#111827"/>
          <stop offset="100%" stop-color="#050505"/>
        </linearGradient>
        <filter id="neon" x="-25%" y="-25%" width="150%" height="150%">
          <feGaussianBlur stdDeviation="5" result="b"/>
          <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>
      <ellipse cx="260" cy="150" rx="215" ry="12" fill="{accent}" opacity="0.22"/>
      <path d="M36,118 L54,84 L126,74 L196,34 L334,30 L422,68 L474,84 L486,118 L478,136 L44,136 Z"
            fill="url(#panda)" stroke="#f5f5f5" stroke-width="3" stroke-linejoin="round"/>
      <path d="M44,104 L482,104" stroke="{accent}" stroke-width="4" filter="url(#neon)"/>
      <path d="M150,72 L198,40 L262,38 L262,72 Z" fill="#18181b" stroke="#e5e7eb" stroke-width="2"/>
      <path d="M272,38 L328,36 L402,68 L272,72 Z" fill="#18181b" stroke="#e5e7eb" stroke-width="2"/>
      <path d="M44,90 L86,86 L82,102 L40,104 Z" fill="#fef08a" filter="url(#neon)"/>
      <rect x="462" y="88" width="20" height="16" rx="2" fill="#ef4444" filter="url(#neon)"/>
      <text x="276" y="98" font-family="'Segoe UI', sans-serif" font-size="14" font-weight="900"
            fill="#ffffff" letter-spacing="2">藤原とうふ店</text>
      <g transform="translate(136, 132)">
        <circle r="31" fill="#09090b" stroke="#f5f5f5" stroke-width="3"/>
        <circle r="19" fill="#d4d4d8"/><circle r="14" fill="#18181b"/><circle r="5" fill="{accent}"/>
      </g>
      <g transform="translate(388, 132)">
        <circle r="31" fill="#09090b" stroke="#f5f5f5" stroke-width="3"/>
        <circle r="19" fill="#d4d4d8"/><circle r="14" fill="#18181b"/><circle r="5" fill="{accent}"/>
      </g>
    </svg>
    """.strip()


def build_home_html(theme_key: str, bookmarks: list, engine: str) -> str:
    t = THEMES.get(theme_key, THEMES["initial-d"])
    accent = t["accent"]
    is_ae86 = theme_key == "initial-d"
    ae86_uri = "data:image/svg+xml;utf8," + urllib.parse.quote(build_ae86_hero_svg(accent))

    if is_ae86:
        hero_html = f"""
        <div class="stage" id="stage">
          <div class="scan-bar"></div>
          <div class="layer active" id="carLayer"><img class="ae86-hero" src="{ae86_uri}" alt="AE86"></div>
          <div class="layer" id="clockLayer"><div class="clock" id="clock">00:00</div></div>
        </div>
        <div class="title-id">DRIMF // INITIAL D</div>
        <div class="subtitle">v{APP_VERSION} • AE86 藤原とうふ店</div>
        """
    else:
        hero_html = f"""
        <div class="clock-solo" id="clock">00:00</div>
        <div class="subtitle">DRIMF BROWSER • v{APP_VERSION}</div>
        """

    tiles = []
    for bm in bookmarks[:8]:
        title = (bm.get("title") or bm["url"]).replace("<", "&lt;").replace(">", "&gt;")
        url = bm["url"].replace('"', "&quot;")
        letter = (title[:1] or "★").upper()
        tiles.append(f'<a class="tile" href="{url}"><div class="tile-icon">{letter}</div><div class="tile-title">{title}</div></a>')

    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="UTF-8"><style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ background:{t['bg']}; color:{t['text']}; font-family:'Segoe UI',system-ui,sans-serif; min-height:100vh; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:24px; overflow:hidden; }}
  .stage {{ position:relative; width:540px; max-width:95vw; height:185px; display:flex; align-items:center; justify-content:center; margin-bottom:6px; }}
  .layer {{ position:absolute; inset:0; display:flex; align-items:center; justify-content:center; opacity:0; pointer-events:none; }}
  .layer.active {{ opacity:1; pointer-events:auto; }}
  .ae86-hero {{ width:100%; max-height:175px; object-fit:contain; filter:drop-shadow(0 0 18px {accent}); }}
  .clock, .clock-solo {{ font-size:74px; font-weight:900; font-family:'Courier New',monospace; letter-spacing:6px; text-shadow:3px 0 {accent}, -3px 0 #22d3ee; }}
  .scan-bar {{ position:absolute; left:-8%; width:116%; height:3px; top:0; opacity:0; z-index:10; background:linear-gradient(90deg, transparent, #22d3ee 20%, {accent} 50%, #fff 80%, transparent); box-shadow:0 0 14px {accent}; pointer-events:none; }}
  .glitch-now .layer {{ opacity:1; animation:cp-jitter 0.12s steps(2) infinite; }}
  .glitch-now .scan-bar {{ opacity:1; animation:cp-sweep 0.42s linear forwards; }}
  @keyframes cp-sweep {{ 0% {{ top:0%; }} 100% {{ top:100%; }} }}
  @keyframes cp-jitter {{ 0% {{ transform:translate(-6px,2px) skewX(-10deg); }} 50% {{ transform:translate(6px,-3px) skewX(10deg); }} 100% {{ transform:translate(-3px,1px) skewX(-5deg); }} }}
  .title-id {{ font-size:26px; font-weight:900; font-style:italic; letter-spacing:4px; color:#fff; text-shadow:3px 3px 0 {accent}; margin-bottom:4px; }}
  .subtitle {{ font-size:12px; font-weight:700; letter-spacing:3px; color:{accent}; margin-bottom:22px; text-transform:uppercase; }}
  .search {{ width:100%; max-width:600px; display:flex; gap:8px; margin-bottom:28px; }}
  .search-field {{ flex:1; display:flex; }}
  .search input {{ width:100%; background:{t['input']}; color:{t['text']}; border:2px solid {t['border']}; border-radius:10px; padding:13px 16px; font-size:15px; outline:none; }}
  .search-btn {{ width:56px; min-width:56px; border:none; border-radius:10px; background:transparent; cursor:pointer; display:flex; align-items:center; justify-content:center; }}
  .search--initial-d .search-field {{ transform:skewX(-12deg); background:{t['input']}; border:2px solid {accent}; border-radius:0; }}
  .search--initial-d input {{ border:none; border-radius:0; background:transparent; transform:skewX(12deg); padding:13px 18px; }}
  .search--initial-d .search-btn {{ transform:skewX(-12deg); border:2px solid {accent}; border-radius:0; }}
  .tiles {{ width:100%; max-width:660px; display:grid; grid-template-columns:repeat(auto-fill, minmax(124px, 1fr)); gap:12px; }}
  .tile {{ background:{t['bar']}; border:1px solid {t['border']}; border-radius:12px; padding:16px 12px; text-decoration:none; color:{t['text']}; display:flex; flex-direction:column; align-items:center; gap:8px; }}
  .tile:hover {{ border-color:{accent}; transform:translateY(-2px); }}
  .tile-icon {{ width:40px; height:40px; border-radius:10px; background:{accent}; color:#fff; display:flex; align-items:center; justify-content:center; font-weight:800; }}
  .tile-title {{ font-size:12px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:100%; }}
  .meta {{ margin-top:16px; font-size:11px; opacity:0.7; }}
</style></head><body>
  {hero_html}
  <form class="search search--{theme_key}" onsubmit="go(event)">
    <div class="search-field"><input id="q" type="text" placeholder="Поиск в базе Drimf или !ai / !calc / !ya / !yt…" autofocus /></div>
    <button type="submit" class="search-btn" aria-label="Найти">
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
        <circle cx="10.5" cy="10.5" r="6.5" stroke="{accent}" stroke-width="2.6"/>
        <line x1="15.5" y1="15.5" x2="21" y2="21" stroke="{accent}" stroke-width="2.8" stroke-linecap="round"/>
      </svg>
    </button>
  </form>
  <div class="tiles">{''.join(tiles)}</div>
  <div class="meta">Ядро: {engine} • Собственная база Drimf SQLite</div>
<script>
  const clockEl = document.getElementById("clock");
  function renderClock() {{
    if (!clockEl) return;
    const d = new Date();
    clockEl.textContent = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
  }}
  renderClock(); setInterval(renderClock, 1000);
  const ENABLE_AE86 = {str(is_ae86).lower()};
  if (ENABLE_AE86) {{
    const stage = document.getElementById("stage"), carLayer = document.getElementById("carLayer"), clockLayer = document.getElementById("clockLayer");
    let showClock = false;
    setInterval(() => {{
      stage.classList.add("glitch-now");
      const sc = setInterval(() => {{
        const r = () => Math.floor(Math.random() * 10);
        if (clockEl) clockEl.textContent = `${{r()}}${{r()}}:${{r()}}${{r()}}`;
      }}, 45);
      setTimeout(() => {{
        clearInterval(sc); showClock = !showClock;
        clockLayer.classList.toggle("active", showClock); carLayer.classList.toggle("active", !showClock);
        stage.classList.remove("glitch-now"); renderClock();
      }}, 420);
    }}, 3000);
  }}
  function go(e) {{ e.preventDefault(); const v = document.getElementById("q").value.trim(); if (v) location.href = "drimf://search?q=" + encodeURIComponent(v); }}
</script></body></html>"""


def build_search_html(query: str, results: list, theme_key: str, engine: str) -> str:
    t = THEMES.get(theme_key, THEMES["initial-d"])
    cards = "".join(
        f'<a class="card" href="{r["url"].replace(chr(34), "&quot;")}">'
        f'<div class="title">{(r.get("title") or r["url"]).replace("<", "&lt;")}</div>'
        f'<div class="url">{r["url"].replace("<", "&lt;")} • визитов: {r.get("visits", 1)}</div></a>'
        for r in results[:30]
    ) or '<div class="empty">В базе Drimf совпадений пока нет. Открой нужные страницы — база проиндексирует их автоматически.</div>'

    enc_q = urllib.parse.quote(query)
    ext_map = {
        "yandex": ("Яндекс", f"https://ya.ru/search/?text={enc_q}"),
        "duckduckgo": ("DuckDuckGo", f"https://duckduckgo.com/?q={enc_q}"),
        "google": ("Google", f"https://www.google.com/search?q={enc_q}"),
    }
    ext_links = "".join(
        f'<a class="btn" href="{u}">Внешний: {lbl}</a>' for lbl, u in ext_map.values()
    )
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="UTF-8"><style>
  body {{ background:{t['bg']}; color:{t['text']}; font-family:'Segoe UI',sans-serif; padding:28px; }}
  .top {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:20px; }}
  .badge {{ background:{t['accent']}; color:#fff; padding:6px 12px; border-radius:8px; font-weight:800; }}
  .btn {{ background:{t['bar']}; color:{t['text']}; border:1px solid {t['border']}; padding:8px 12px; border-radius:8px; text-decoration:none; font-weight:700; font-size:12px; }}
  .card {{ display:block; background:{t['bar']}; border:1px solid {t['border']}; border-radius:10px; padding:14px 16px; margin-bottom:10px; text-decoration:none; color:{t['text']}; }}
  .card:hover {{ border-color:{t['accent']}; }}
  .title {{ font-weight:700; margin-bottom:4px; }}
  .url {{ font-size:12px; opacity:0.75; }}
</style></head><body>
  <div class="top">
    <div class="badge">DRIMF DB ({engine})</div>
    <div>Запрос: <b>{query.replace("<", "&lt;")}</b></div>
    <a class="btn" href="drimf://home">Табло</a>
    {ext_links}
  </div>
  {cards}
</body></html>"""


class SkewAddressBar(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.skew_enabled = False
        self.accent = "#dc2626"
        self.fill_color = "#161616"

    def set_skew(self, enabled: bool, fill_color: str, accent: str):
        self.skew_enabled = enabled
        self.fill_color = fill_color
        self.accent = accent
        self.setTextMargins(18 if enabled else 10, 2, 18 if enabled else 10, 2)
        self.update()

    def paintEvent(self, event):
        if not self.skew_enabled:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        shift = 8.0
        poly = QPolygonF([
            QPointF(r.left() + shift, r.top()), QPointF(r.right(), r.top()),
            QPointF(r.right() - shift, r.bottom()), QPointF(r.left(), r.bottom()),
        ])
        painter.setBrush(QColor(self.fill_color))
        painter.setPen(QPen(QColor(self.accent), 2))
        painter.drawPolygon(poly)
        painter.end()
        super().paintEvent(event)


class LoupeCutoutButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.skew_enabled = False
        self.accent = "#dc2626"
        self.setFixedSize(44, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_style(self, skew: bool, _bg_color: str, accent: str):
        self.skew_enabled = skew
        self.accent = accent
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.skew_enabled:
            shift = 6.5
            poly = QPolygonF([
                QPointF(r.left() + shift, r.top()), QPointF(r.right(), r.top()),
                QPointF(r.right() - shift, r.bottom()), QPointF(r.left(), r.bottom()),
            ])
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(self.accent), 1.8))
            painter.drawPolygon(poly)
        buf = QPixmap(self.size())
        buf.fill(Qt.GlobalColor.transparent)
        bp = QPainter(buf)
        bp.setRenderHint(QPainter.RenderHint.Antialiasing)
        bp.setBrush(QColor(self.accent))
        bp.setPen(Qt.PenStyle.NoPen)
        bp.drawRoundedRect(r.adjusted(4, 4, -4, -4), 6, 6)
        bp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        cx, cy = r.center().x() - 1.5, r.center().y() - 1.5
        bp.setPen(QPen(Qt.GlobalColor.transparent, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        bp.setBrush(Qt.BrushStyle.NoBrush)
        bp.drawEllipse(QPointF(cx, cy), 5.6, 5.6)
        bp.drawLine(QPointF(cx + 4.2, cy + 4.2), QPointF(cx + 9.5, cy + 9.5))
        bp.end()
        painter.drawPixmap(0, 0, buf)
        painter.end()


class AIStreamWorker(QThread):
    chunk = pyqtSignal(str)
    done = pyqtSignal(str)

    def __init__(self, provider: str, base_url: str, model: str, api_key: str, messages: list):
        super().__init__()
        self.provider, self.base_url, self.model, self.api_key, self.messages = (
            provider, base_url.rstrip("/"), model, api_key, messages
        )

    def run(self):
        full = []
        try:
            if self.provider == "ollama":
                url = f"{self.base_url}/api/chat"
                headers = {"Content-Type": "application/json"}
            else:
                url = f"{self.base_url}/chat/completions"
                headers = {"Content-Type": "application/json"}
                if self.api_key:
                    headers["Authorization"] = f"Bearer {self.api_key}"
            req = urllib.request.Request(
                url, data=json.dumps({"model": self.model, "messages": self.messages, "stream": True}).encode("utf-8"),
                headers=headers, method="POST"
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                for raw_line in resp:
                    if self.isInterruptionRequested():
                        break
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if line == "[DONE]":
                        break
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    delta = (
                        (obj.get("message") or {}).get("content")
                        if self.provider == "ollama"
                        else (((obj
