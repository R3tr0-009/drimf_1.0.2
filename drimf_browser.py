import sys
import os
import re
import ast
import json
import time
import shutil
import sqlite3
import threading
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime

from PyQt6.QtCore import (
    QUrl, Qt, QPoint, QTimer, QThread,
    pyqtSignal, QPropertyAnimation, QEasingCurve
)
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QTabWidget, QWidget, QVBoxLayout,
    QHBoxLayout, QGridLayout, QFormLayout, QLineEdit, QPushButton, QComboBox,
    QLabel, QProgressBar, QFileDialog, QDialog, QListWidget, QListWidgetItem,
    QScrollArea, QTextEdit, QTextBrowser, QDockWidget, QMenu, QFrame,
    QGraphicsOpacityEffect, QCheckBox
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
APP_VERSION = "1.1.0"
HOME_URL = "drimf://home"
SEARCH_PREFIX = "drimf://search"
SETTINGS_URL = "drimf://settings"


def resource_path(relative_path: str) -> str:
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


DATA_DIR = os.path.join(os.path.expanduser("~"), ".drimf_browser")
PROFILE_DIR = os.path.join(DATA_DIR, "profile")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
USER_WALLPAPERS_DIR = os.path.join(DATA_DIR, "wallpapers")
os.makedirs(PROFILE_DIR, exist_ok=True)
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(USER_WALLPAPERS_DIR, exist_ok=True)

DB_FILE = os.path.join(DATA_DIR, "drimf_db.sqlite")
NOTES_FILE = os.path.join(DATA_DIR, "notes.txt")
SESSION_FILE = os.path.join(DATA_DIR, "session.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
DOWNLOADS_FILE = os.path.join(DATA_DIR, "downloads.json")
AI_CHAT_FILE = os.path.join(DATA_DIR, "ai_chat.json")
AI_CFG_FILE = os.path.join(DATA_DIR, "ai_config.json")

ICON_PRESETS = [
    ("drimf_pulse", "Drimf Pulse"),
    ("drimf_cobalt", "Drimf Cobalt"),
    ("drimf_emerald", "Drimf Emerald"),
    ("drimf_mono", "Drimf Mono"),
]

WALLPAPER_PRESETS = [
    ("none", "Без обоев"),
    ("grid_indigo", "Grid Indigo"),
    ("aurora_emerald", "Aurora Emerald"),
    ("sunset_slate", "Sunset Slate"),
    ("custom", "Свой файл…"),
]

DEFAULT_SETTINGS = {
    "theme": "dark",
    "engine": "drimf",
    "icon_preset": "drimf_pulse",
    "wallpaper_mode": "none",
    "wallpaper_path": "",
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
        "btn_text": "#f4f4f5", "badge": "DRIMF OLED"
    },
    "light": {
        "bg": "#f4f4f5", "bar": "#ffffff", "btn": "#e4e4e7", "btn_hover": "#d4d4d8",
        "text": "#18181b", "input": "#f4f4f5", "accent": "#2563eb", "border": "#d4d4d8",
        "btn_text": "#18181b", "badge": "DRIMF LIGHT"
    },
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
        cfg["theme"] = "dark"
    return cfg


def safe_calc(expr: str) -> str:
    ops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b if b != 0 else float("nan"),
        ast.Pow: lambda a, b: a ** b,
    }

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = _eval(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](_eval(node.left), _eval(node.right))
        raise ValueError("bad expr")

    try:
        val = _eval(ast.parse(expr.strip(), mode="eval"))
        if isinstance(val, float) and val != val:
            return "Деление на ноль"
        return f"{val:g}" if isinstance(val, float) else str(val)
    except Exception:
        return "Ошибка выражения"


def icon_path_for_preset(preset: str) -> str:
    candidates = [
        resource_path(os.path.join("icons", f"{preset}.ico")),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons", f"{preset}.ico"),
        resource_path("icon.ico"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return ""


def resolve_wallpaper_uri(settings: dict) -> str:
    mode = settings.get("wallpaper_mode", "none")
    path = ""
    if mode == "custom":
        path = settings.get("wallpaper_path", "")
    elif mode != "none":
        candidates = [
            resource_path(os.path.join("wallpapers", f"{mode}.png")),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "wallpapers", f"{mode}.png"),
            os.path.join(USER_WALLPAPERS_DIR, f"{mode}.png"),
        ]
        for c in candidates:
            if os.path.exists(c):
                path = c
                break
    if path and os.path.exists(path):
        return QUrl.fromLocalFile(os.path.abspath(path)).toString()
    return ""


class DrimfDB:
    def __init__(self, path: str = DB_FILE):
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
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
                    created_at TEXT NOT NULL
                );
            """)

    def index_page(self, url: str, title: str = "", snippet: str = ""):
        if not url.startswith(("http://", "https://")):
            return
        domain = urllib.parse.urlparse(url).netloc or "web"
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

    def add_bookmark(self, url: str, title: str = ""):
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO bookmarks(url, title, created_at) VALUES(?, ?, ?) "
                "ON CONFLICT(url) DO UPDATE SET title = excluded.title",
                (url, (title or url)[:120], datetime.now().strftime("%d.%m %H:%M")),
            )

    def remove_bookmark(self, url: str):
        with self._lock, self.conn:
            self.conn.execute("DELETE FROM bookmarks WHERE url = ?", (url,))

    def is_bookmarked(self, url: str) -> bool:
        with self._lock:
            return self.conn.execute("SELECT 1 FROM bookmarks WHERE url = ?", (url,)).fetchone() is not None

    def list_bookmarks(self, limit: int = 24) -> list:
        with self._lock:
            return [dict(r) for r in self.conn.execute("SELECT url, title FROM bookmarks ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()]

    def list_history(self, limit: int = 200) -> list:
        with self._lock:
            return [dict(r) for r in self.conn.execute("SELECT url, title, visits, last_visit FROM pages ORDER BY last_visit DESC, visits DESC LIMIT ?", (limit,)).fetchall()]

    def clear_history(self):
        with self._lock, self.conn:
            self.conn.execute("DELETE FROM pages")

    def search(self, query: str, limit: int = 30) -> list:
        q = (query or "").strip().lower()
        with self._lock:
            if not q:
                return [dict(r) for r in self.conn.execute("SELECT url, title, visits FROM pages ORDER BY visits DESC LIMIT ?", (limit,)).fetchall()]
            like = f"%{q}%"
            rows = self.conn.execute(
                """
                SELECT p.url, COALESCE(NULLIF(b.title, ''), NULLIF(p.title, ''), p.url) AS title, p.visits
                FROM pages p LEFT JOIN bookmarks b ON b.url = p.url
                WHERE lower(p.title) LIKE ? OR lower(p.url) LIKE ? OR lower(p.snippet) LIKE ?
                ORDER BY p.visits DESC LIMIT ?
                """,
                (like, like, like, limit),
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
        if self.block_ads and any(d in info.requestUrl().toString().lower() for d in BLOCKED_DOMAINS):
            info.block(True)


def build_home_html(theme_key: str, bookmarks: list, engine: str, wallpaper_uri: str) -> str:
    t = THEMES.get(theme_key, THEMES["dark"])
    accent = t["accent"]
    bg_css = (
        f"background: linear-gradient(rgba(10,11,16,0.58), rgba(10,11,16,0.78)), url('{wallpaper_uri}') center/cover fixed;"
        if wallpaper_uri else f"background: {t['bg']};"
    )
    tiles = "".join(
        f'<a class="tile" href="{bm["url"].replace(chr(34), "&quot;")}">'
        f'<div class="tile-icon">{((bm.get("title") or bm["url"])[:1]).upper()}</div>'
        f'<div class="tile-title">{(bm.get("title") or bm["url"]).replace("<", "&lt;")}</div></a>'
        for bm in bookmarks[:8]
    )
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="UTF-8"><style>
  * {{ box-sizing:border-box; margin:0; padding:0; }}
  body {{ {bg_css} color:{t['text']}; font-family:'Segoe UI',system-ui,sans-serif; min-height:100vh; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:28px; }}
  .clock {{ font-size:72px; font-weight:900; font-family:'Courier New',monospace; letter-spacing:5px; text-shadow:0 6px 28px rgba(0,0,0,0.65); }}
  .sub {{ font-size:12px; font-weight:700; letter-spacing:3px; color:{accent}; margin-bottom:24px; text-transform:uppercase; }}
  .search {{ width:100%; max-width:580px; display:flex; gap:8px; margin-bottom:28px; }}
  .search input {{ flex:1; background:rgba(15,16,22,0.82); color:#f4f4f5; border:1px solid {t['border']}; border-radius:12px; padding:14px 16px; font-size:15px; outline:none; }}
  .search input:focus {{ border-color:{accent}; }}
  .search button {{ width:54px; border:none; border-radius:12px; background:{accent}; color:#fff; font-size:18px; font-weight:800; cursor:pointer; }}
  .tiles {{ width:100%; max-width:660px; display:grid; grid-template-columns:repeat(auto-fill,minmax(128px,1fr)); gap:12px; }}
  .tile {{ background:rgba(20,20,28,0.78); border:1px solid {t['border']}; border-radius:14px; padding:16px 12px; text-decoration:none; color:#f4f4f5; display:flex; flex-direction:column; align-items:center; gap:8px; }}
  .tile:hover {{ border-color:{accent}; transform:translateY(-2px); }}
  .tile-icon {{ width:40px; height:40px; border-radius:11px; background:{accent}; display:flex; align-items:center; justify-content:center; font-weight:800; }}
  .tile-title {{ font-size:12px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:100%; }}
  .meta {{ margin-top:18px; font-size:11px; opacity:0.75; }}
</style></head><body>
  <div class="clock" id="clock">00:00</div>
  <div class="sub">DRIMF BROWSER • v{APP_VERSION}</div>
  <form class="search" onsubmit="go(event)">
    <input id="q" type="text" placeholder="Поиск в базе Drimf или !ai / !calc / !ya / !yt…" autofocus />
    <button type="submit">⌕</button>
  </form>
  <div class="tiles">{tiles}</div>
  <div class="meta">База: {engine} • SQLite индекс активен</div>
<script>
  const el = document.getElementById("clock");
  const tick = () => {{ const d = new Date(); el.textContent = String(d.getHours()).padStart(2,"0")+":"+String(d.getMinutes()).padStart(2,"0"); }};
  tick(); setInterval(tick, 1000);
  function go(e){{ e.preventDefault(); const v = document.getElementById("q").value.trim(); if(v) location.href="drimf://search?q="+encodeURIComponent(v); }}
</script></body></html>"""


def build_search_html(query: str, results: list, theme_key: str, engine: str) -> str:
    t = THEMES.get(theme_key, THEMES["dark"])
    cards = "".join(
        f'<a class="card" href="{r["url"].replace(chr(34), "&quot;")}">'
        f'<div class="title">{(r.get("title") or r["url"]).replace("<", "&lt;")}</div>'
        f'<div class="url">{r["url"].replace("<", "&lt;")} • визитов: {r.get("visits", 1)}</div></a>'
        for r in results[:30]
    ) or '<div class="empty">В базе Drimf совпадений пока нет.</div>'
    enc_q = urllib.parse.quote(query)
    ext = "".join(
        f'<a class="btn" href="{u}">{lbl}</a>'
        for lbl, u in (
            ("Яндекс", f"https://ya.ru/search/?text={enc_q}"),
            ("DuckDuckGo", f"https://duckduckgo.com/?q={enc_q}"),
            ("Google", f"https://www.google.com/search?q={enc_q}"),
        )
    )
    return f"""<!DOCTYPE html><html><head><meta charset="UTF-8"><style>
      body {{ background:{t['bg']}; color:{t['text']}; font-family:'Segoe UI',sans-serif; padding:28px; }}
      .top {{ display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-bottom:20px; }}
      .badge {{ background:{t['accent']}; color:#fff; padding:6px 12px; border-radius:8px; font-weight:800; }}
      .btn {{ background:{t['bar']}; color:{t['text']}; border:1px solid {t['border']}; padding:8px 12px; border-radius:8px; text-decoration:none; font-size:12px; font-weight:700; }}
      .card {{ display:block; background:{t['bar']}; border:1px solid {t['border']}; border-radius:12px; padding:14px 16px; margin-bottom:10px; text-decoration:none; color:{t['text']}; }}
      .card:hover {{ border-color:{t['accent']}; }}
      .title {{ font-weight:700; margin-bottom:4px; }}
      .url {{ font-size:12px; opacity:0.75; }}
    </style></head><body>
      <div class="top"><div class="badge">DRIMF DB ({engine})</div><div>Запрос: <b>{query.replace("<","&lt;")}</b></div><a class="btn" href="drimf://home">Табло</a>{ext}</div>
      {cards}
    </body></html>"""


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
                for raw in resp:
                    if self.isInterruptionRequested():
                        break
                    line = raw.decode("utf-8", errors="ignore").strip()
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
                        else (((obj.get("choices") or [{}])[0].get("delta") or {}).get("content"))
                    ) or ""
                    if delta:
                        full.append(delta)
                        self.chunk.emit(delta)
        except Exception as e:
            err = f"\n[Провайдер недоступен: {e}]"
            full.append(err)
            self.chunk.emit(err)
        self.done.emit("".join(full))


class DrimfAIDock(QDockWidget):
    def __init__(self, browser_window):
        super().__init__("Drimf AI", browser_window)
        self.browser_window = browser_window
        self.worker = None
        self.streaming_buf = ""
        self.setMinimumWidth(360)
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea)

        cfg = load_json(AI_CFG_FILE, {"provider": "ollama", "base_url": "http://127.0.0.1:11434", "model": "qwen2.5:7b", "api_key": ""})
        root = QFrame()
        root.setObjectName("aiCard")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        hdr = QHBoxLayout()
        title = QLabel("✦ DRIMF AI")
        title.setStyleSheet("font-size:13px; font-weight:800;")
        self.status_dot = QLabel("● Готов")
        self.status_dot.setStyleSheet("color:#22c55e; font-size:11px; font-weight:700;")
        hdr.addWidget(title); hdr.addStretch(); hdr.addWidget(self.status_dot)

        row1 = QHBoxLayout()
        self.provider_box = QComboBox()
        self.provider_box.addItem("Ollama (без лимитов)", "ollama")
        self.provider_box.addItem("OpenAI-API", "openai")
        if (i := self.provider_box.findData(cfg.get("provider", "ollama"))) != -1:
            self.provider_box.setCurrentIndex(i)
        self.model_input = QLineEdit(cfg.get("model", "qwen2.5:7b"))
        self.btn_ping = QPushButton("Тест")
        row1.addWidget(self.provider_box); row1.addWidget(self.model_input); row1.addWidget(self.btn_ping)

        row2 = QHBoxLayout()
        self.url_input = QLineEdit(cfg.get("base_url", "http://127.0.0.1:11434"))
        self.key_input = QLineEdit(cfg.get("api_key", ""))
        self.key_input.setPlaceholderText("API Key")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        row2.addWidget(self.url_input); row2.addWidget(self.key_input)

        chips = QHBoxLayout()
        self.btn_page = QPushButton("Конспект")
        self.btn_translate = QPushButton("Перевод RU")
        self.btn_stop = QPushButton("Стоп")
        self.btn_clear = QPushButton("Очистить")
        for b in (self.btn_page, self.btn_translate, self.btn_stop, self.btn_clear):
            b.setProperty("chip", True)
            chips.addWidget(b)

        self.chat_view = QTextBrowser()
        self.chat_view.setObjectName("aiChat")
        self.chat_view.setOpenExternalLinks(False)

        inp = QHBoxLayout()
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Спроси Drimf AI…")
        self.btn_send = QPushButton("Отправить")
        self.btn_send.setProperty("primary", True)
        inp.addWidget(self.prompt_input); inp.addWidget(self.btn_send)

        for item in (hdr, row1, row2, chips):
            lay.addLayout(item)
        lay.addWidget(self.chat_view, 1)
        lay.addLayout(inp)
        self.setWidget(root)

        self.messages = load_json(AI_CHAT_FILE, [])
        self.render_chat()

        self.btn_ping.clicked.connect(self.check_provider)
        self.btn_send.clicked.connect(self.send_prompt)
        self.prompt_input.returnPressed.connect(self.send_prompt)
        self.btn_page.clicked.connect(lambda: self.with_page_text("Сделай краткий конспект страницы:\n"))
        self.btn_translate.clicked.connect(lambda: self.with_page_text("Переведи на русский язык:\n"))
        self.btn_stop.clicked.connect(self.stop_worker)
        self.btn_clear.clicked.connect(self.clear_chat)

    def apply_theme_colors(self, accent: str, border: str, surface: str):
        self.setStyleSheet(f"""
            QFrame#aiCard {{ background:{surface}; border:1px solid {border}; border-radius:12px; }}
            QTextBrowser#aiChat {{ background:rgba(9,10,14,0.65); border:1px solid {border}; border-radius:10px; padding:10px; }}
            QPushButton[chip="true"] {{ padding:4px 8px; font-size:11px; border-radius:8px; }}
            QPushButton[primary="true"] {{ background:{accent}; color:#fff; border:none; border-radius:8px; padding:7px 14px; }}
        """)

    def check_provider(self):
        base = self.url_input.text().strip().rstrip("/") or "http://127.0.0.1:11434"
        try:
            with urllib.request.urlopen(f"{base}/api/tags", timeout=3) as resp:
                models = [m.get("name") for m in json.loads(resp.read().decode("utf-8")).get("models", []) if m.get("name")]
                if models:
                    self.model_input.setText(models[0])
                    self.status_dot.setText(f"● {models[0]}")
                    self.status_dot.setStyleSheet("color:#22c55e; font-size:11px; font-weight:700;")
                else:
                    self.status_dot.setText("● Нет моделей")
        except Exception:
            self.status_dot.setText("● Оффлайн")
            self.status_dot.setStyleSheet("color:#f59e0b; font-size:11px; font-weight:700;")

    def render_chat(self, live_assistant: str = ""):
        accent = THEMES.get(self.browser_window.settings["theme"], THEMES["dark"])["accent"]
        html = []
        for m in self.messages[-40:]:
            is_user = m.get("role") == "user"
            txt = (m.get("content") or "").replace("<", "&lt;").replace("\n", "<br>")
            if is_user:
                html.append(f"<div style='margin:8px 0;padding:9px 12px;border-radius:10px;background:rgba(99,102,241,0.22);border:1px solid rgba(99,102,241,0.45);'><b>Вы</b><br>{txt}</div>")
            else:
                html.append(f"<div style='margin:8px 0;padding:9px 12px;border-radius:10px;background:rgba(255,255,255,0.05);border-left:3px solid {accent};'><b>Drimf AI</b><br>{txt}</div>")
        if live_assistant:
            txt = live_assistant.replace("<", "&lt;").replace("\n", "<br>")
            html.append(f"<div style='margin:8px 0;padding:9px 12px;border-radius:10px;background:rgba(255,255,255,0.05);border-left:3px solid {accent};'><b>Drimf AI</b><br>{txt}▍</div>")
        self.chat_view.setHtml("".join(html) or "<div style='opacity:0.7;padding:8px;'>Запусти Ollama для локального чата без лимитов или укажи OpenAI-совместимый API.</div>")
        sb = self.chat_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def clear_chat(self):
        self.messages = []
        save_json(AI_CHAT_FILE, self.messages)
        self.render_chat()

    def with_page_text(self, prefix: str):
        tab = self.browser_window.current_browser()
        if tab:
            tab.page().toPlainText(lambda text: self.ask_ai(prefix + text[:4500]))

    def send_prompt(self):
        text = self.prompt_input.text().strip()
        if not text or (self.worker and self.worker.isRunning()):
            return
        self.prompt_input.clear()
        self.ask_ai(text)

    def ask_ai(self, text: str):
        save_json(AI_CFG_FILE, {
            "provider": self.provider_box.currentData(),
            "base_url": self.url_input.text().strip() or "http://127.0.0.1:11434",
            "model": self.model_input.text().strip() or "qwen2.5:7b",
            "api_key": self.key_input.text().strip(),
        })
        self.messages.append({"role": "user", "content": text})
        payload = [{"role": "system", "content": "Ты встроенный ассистент Drimf Browser."}] + self.messages[-16:]
        self.streaming_buf = ""
        self.btn_send.setEnabled(False)
        self.status_dot.setText("● Думает...")
        self.render_chat("")
        self.worker = AIStreamWorker(
            self.provider_box.currentData(),
            self.url_input.text().strip() or "http://127.0.0.1:11434",
            self.model_input.text().strip() or "qwen2.5:7b",
            self.key_input.text().strip(),
            payload,
        )
        self.worker.chunk.connect(self._on_chunk)
        self.worker.done.connect(self._on_done)
        self.worker.start()

    def _on_chunk(self, delta: str):
        self.streaming_buf += delta
        self.render_chat(self.streaming_buf)

    def _on_done(self, full_text: str):
        self.messages.append({"role": "assistant", "content": full_text})
        save_json(AI_CHAT_FILE, self.messages[-120:])
        self.streaming_buf = ""
        self.btn_send.setEnabled(True)
        self.status_dot.setText("● Готов")
        self.render_chat()

    def stop_worker(self):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(1200)
        self.btn_send.setEnabled(True)
        self.status_dot.setText("● Готов")


class HardwareWorker(QThread):
    metrics_ready = pyqtSignal(dict)

    def run(self):
        data = {"cpu": None, "ram": None, "gpu": None, "gpu_temp": None}
        if psutil is not None:
            try:
                data["cpu"] = round(psutil.cpu_percent(interval=0.2), 1)
                data["ram"] = round(psutil.virtual_memory().percent, 1)
            except Exception:
                pass
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=1.2, creationflags=flags
            )
            if res.returncode == 0 and res.stdout.strip():
                parts = [p.strip() for p in res.stdout.splitlines()[0].split(",")]
                if len(parts) >= 2:
                    data["gpu"], data["gpu_temp"] = float(parts[0]), float(parts[1])
        except Exception:
            pass
        self.metrics_ready.emit(data)


class AnimatedBar(QProgressBar):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRange(0, 1000)
        self.setTextVisible(False)
        self.setFixedHeight(12)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(350)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def set_percent(self, pct):
        target = 0 if pct is None else max(0, min(1000, int(pct * 10)))
        self._anim.stop(); self._anim.setStartValue(self.value()); self._anim.setEndValue(target); self._anim.start()


class HardwareOverlay(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("hwOverlay")
        self.setFixedSize(560, 156)
        self.worker = None
        self._last_tick = time.perf_counter()
        self._fps = 60.0
        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.0)
        self.setGraphicsEffect(self._opacity)

        grid = QGridLayout(self)
        grid.setContentsMargins(16, 14, 16, 14)
        self.lbl_title = QLabel("DRIMF DYNO // TELEMETRY")
        self.lbl_fps = QLabel("FPS: 60")
        self.btn_close = QPushButton("✕")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.clicked.connect(self.hide_animated)

        self.lbl_cpu, self.bar_cpu = QLabel("CPU: --%"), AnimatedBar()
        self.lbl_gpu, self.bar_gpu = QLabel("GPU: N/A"), AnimatedBar()
        self.lbl_ram, self.bar_ram = QLabel("RAM: --%"), AnimatedBar()
        self.lbl_temp = QLabel("GPU TEMP: N/A")

        grid.addWidget(self.lbl_title, 0, 0, 1, 2)
        grid.addWidget(self.lbl_fps, 0, 2, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.btn_close, 0, 3, Qt.AlignmentFlag.AlignRight)
        grid.addWidget(self.lbl_cpu, 1, 0); grid.addWidget(self.bar_cpu, 1, 1)
        grid.addWidget(self.lbl_gpu, 1, 2); grid.addWidget(self.bar_gpu, 1, 3)
        grid.addWidget(self.lbl_ram, 2, 0); grid.addWidget(self.bar_ram, 2, 1)
        grid.addWidget(self.lbl_temp, 2, 2, 1, 2)

        self.timer = QTimer(self)
        self.timer.setInterval(1200)
        self.timer.timeout.connect(self.poll)
        self._pos_anim = QPropertyAnimation(self, b"pos", self); self._pos_anim.setDuration(220); self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim = QPropertyAnimation(self._opacity, b"opacity", self); self._fade_anim.setDuration(200)
        self.hide()

    def apply_accent(self, bg: str, border: str, accent: str, text: str):
        self.setStyleSheet(f"QFrame#hwOverlay {{ background:rgba(12,12,16,0.95); border:2px solid {accent}; border-radius:12px; }} QFrame#hwOverlay QLabel {{ color:{text}; background:transparent; font-weight:700; }}")
        self.lbl_title.setStyleSheet(f"color:{accent}; font-weight:800;")
        for b in (self.bar_cpu, self.bar_gpu, self.bar_ram):
            b.setStyleSheet(f"QProgressBar {{ background:{bg}; border:1px solid {border}; border-radius:5px; }} QProgressBar::chunk {{ background:{accent}; border-radius:4px; }}")

    def _target_pos(self) -> QPoint:
        pw = self.parentWidget().width() if self.parentWidget() else self.width()
        return QPoint(max(12, (pw - self.width()) // 2), 80)

    def reposition(self):
        if self.isVisible():
            self.move(self._target_pos())

    def toggle_animated(self):
        self.hide_animated() if self.isVisible() else self.show_animated()

    def show_animated(self):
        target = self._target_pos()
        start = QPoint(target.x(), target.y() - 24)
        self.move(start); self.show(); self.raise_()
        self._pos_anim.stop(); self._pos_anim.setStartValue(start); self._pos_anim.setEndValue(target); self._pos_anim.start()
        self._fade_anim.stop(); self._fade_anim.setStartValue(0.0); self._fade_anim.setEndValue(1.0); self._fade_anim.start()
        self._last_tick = time.perf_counter()
        self.poll(); self.timer.start()

    def hide_animated(self):
        self.timer.stop()
        cur = self.pos()
        end = QPoint(cur.x(), cur.y() - 18)
        self._pos_anim.stop(); self._pos_anim.setStartValue(cur); self._pos_anim.setEndValue(end); self._pos_anim.start()
        self._fade_anim.stop(); self._fade_anim.setStartValue(self._opacity.opacity()); self._fade_anim.setEndValue(0.0)
        try:
            self._fade_anim.finished.disconnect(self.hide)
        except Exception:
            pass
        self._fade_anim.finished.connect(self.hide)
        self._fade_anim.start()

    def poll(self):
        now = time.perf_counter()
        dt = max(1e-3, now - self._last_tick)
        self._last_tick = now
        self._fps = 0.7 * self._fps + 0.3 * min(240.0, 1.0 / dt)
        self.lbl_fps.setText(f"FPS: {self._fps:.0f}")
        if not (self.worker and self.worker.isRunning()):
            self.worker = HardwareWorker()
            self.worker.metrics_ready.connect(self.update_ui)
            self.worker.start()

    def update_ui(self, data: dict):
        cpu, ram, gpu, temp = data.get("cpu"), data.get("ram"), data.get("gpu"), data.get("gpu_temp")
        self.lbl_cpu.setText(f"CPU: {cpu:.1f}%" if cpu is not None else "CPU: N/A"); self.bar_cpu.set_percent(cpu)
        self.lbl_ram.setText(f"RAM: {ram:.1f}%" if ram is not None else "RAM: N/A"); self.bar_ram.set_percent(ram)
        self.lbl_gpu.setText(f"GPU: {gpu:.0f}%" if gpu is not None else "GPU: N/A"); self.bar_gpu.set_percent(gpu)
        self.lbl_temp.setText(f"GPU TEMP: {temp:.0f}°C" if temp is not None else "GPU TEMP: N/A")


class SettingsDialog(QDialog):
    def __init__(self, browser_window):
        super().__init__(browser_window)
        self.win = browser_window
        self.setWindowTitle(f"Настройки {APP_NAME} v{APP_VERSION}")
        self.resize(540, 560)
        lay = QVBoxLayout(self)
        form = QFormLayout()

        self.theme_box = QComboBox()
        for lbl, key in (("Чёрная OLED", "dark"), ("Белая", "light")):
            self.theme_box.addItem(lbl, key)
        if (i := self.theme_box.findData(self.win.settings["theme"])) != -1:
            self.theme_box.setCurrentIndex(i)

        self.engine_box = QComboBox()
        for lbl, key in (("Drimf DB (своя база)", "drimf"), ("Яндекс", "yandex"), ("DuckDuckGo", "duckduckgo"), ("Google", "google")):
            self.engine_box.addItem(lbl, key)
        if (i := self.engine_box.findData(self.win.settings["engine"])) != -1:
            self.engine_box.setCurrentIndex(i)

        # Переключатель значка приложения (как в Discord — с превью иконки)
        icon_row = QHBoxLayout()
        self.icon_box = QComboBox()
        for key, label in ICON_PRESETS:
            p = icon_path_for_preset(key)
            self.icon_box.addItem(QIcon(p) if p else QIcon(), label, key)
        if (i := self.icon_box.findData(self.win.settings.get("icon_preset", "drimf_pulse"))) != -1:
            self.icon_box.setCurrentIndex(i)
        self.icon_preview = QLabel()
        self.icon_preview.setFixedSize(28, 28)
        self._sync_icon_preview()
        self.icon_box.currentIndexChanged.connect(self._sync_icon_preview)
        icon_row.addWidget(self.icon_preview)
        icon_row.addWidget(self.icon_box, 1)

        # Обои из репозитория + свой файл
        wp_row = QHBoxLayout()
        self.wp_box = QComboBox()
        for key, label in WALLPAPER_PRESETS:
            self.wp_box.addItem(label, key)
        if (i := self.wp_box.findData(self.win.settings.get("wallpaper_mode", "none"))) != -1:
            self.wp_box.setCurrentIndex(i)
        self.wp_path = QLineEdit(self.win.settings.get("wallpaper_path", ""))
        self.wp_path.setPlaceholderText("Путь к своему файлу обоев…")
        btn_browse = QPushButton("Выбрать")
        btn_browse.clicked.connect(self.pick_wallpaper)
        wp_row.addWidget(self.wp_box)
        wp_row.addWidget(self.wp_path, 1)
        wp_row.addWidget(btn_browse)

        form.addRow("Тема:", self.theme_box)
        form.addRow("Поисковый движок:", self.engine_box)
        form.addRow("Значок приложения:", icon_row)
        form.addRow("Обои табло:", wp_row)
        lay.addLayout(form)

        self.chk_ads = QCheckBox("Блокировать рекламу и трекеры")
        self.chk_ads.setChecked(bool(self.win.settings["block_ads"]))
        self.chk_bm = QCheckBox("Вывести панель закладок на вид")
        self.chk_bm.setChecked(bool(self.win.settings["show_bookmarks_bar"]))
        self.chk_badge = QCheckBox("Вывести бейдж темы на панель")
        self.chk_badge.setChecked(bool(self.win.settings["show_badge"]))
        self.chk_engine = QCheckBox("Вывести выбор движка на панель")
        self.chk_engine.setChecked(bool(self.win.settings["show_engine_box"]))
        self.chk_theme = QCheckBox("Вывести выбор темы на панель")
        self.chk_theme.setChecked(bool(self.win.settings["show_theme_box"]))
        for c in (self.chk_ads, self.chk_bm, self.chk_badge, self.chk_engine, self.chk_theme):
            lay.addWidget(c)

        self.btn_checks = {}
        for key, label in (("mute", "Звук вкладки"), ("ai", "Drimf AI"), ("dyno", "Dyno (нагрузка/FPS)"), ("tools", "Инструменты"), ("history", "История"), ("downloads", "Загрузки")):
            cb = QCheckBox(f"На панель: {label}")
            cb.setChecked(bool(self.win.settings["toolbar_buttons"].get(key, False)))
            self.btn_checks[key] = cb
            lay.addWidget(cb)

        bottom = QHBoxLayout()
        btn_notes = QPushButton("Заметки")
        btn_notes.clicked.connect(self.win.show_notes)
        btn_export = QPushButton("Экспорт JSON")
        btn_export.clicked.connect(self.win.export_profile)
        btn_save = QPushButton("Сохранить")
        btn_save.clicked.connect(self.apply_and_close)
        bottom.addWidget(btn_notes); bottom.addWidget(btn_export); bottom.addStretch(); bottom.addWidget(btn_save)
        lay.addLayout(bottom)

    def _sync_icon_preview(self):
        preset = self.icon_box.currentData()
        p = icon_path_for_preset(preset)
        if p:
            self.icon_preview.setPixmap(QPixmap(p).scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def pick_wallpaper(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбрать обои", "", "Изображения (*.png *.jpg *.jpeg *.webp)")
        if not path:
            return
        ext = os.path.splitext(path)[1].lower() or ".png"
        dst = os.path.join(USER_WALLPAPERS_DIR, f"custom_wallpaper{ext}")
        try:
            shutil.copy2(path, dst)
            path = dst
        except Exception:
            pass
        self.wp_path.setText(path)
        idx = self.wp_box.findData("custom")
        if idx != -1:
            self.wp_box.setCurrentIndex(idx)

    def apply_and_close(self):
        s = self.win.settings
        s["theme"] = self.theme_box.currentData()
        s["engine"] = self.engine_box.currentData()
        s["icon_preset"] = self.icon_box.currentData()
        s["wallpaper_mode"] = self.wp_box.currentData()
        s["wallpaper_path"] = self.wp_path.text().strip()
        s["block_ads"] = self.chk_ads.isChecked()
        s["show_bookmarks_bar"] = self.chk_bm.isChecked()
        s["show_badge"] = self.chk_badge.isChecked()
        s["show_engine_box"] = self.chk_engine.isChecked()
        s["show_theme_box"] = self.chk_theme.isChecked()
        for k, cb in self.btn_checks.items():
            s["toolbar_buttons"][k] = cb.isChecked()
        save_json(SETTINGS_FILE, s)
        self.win.apply_settings()
        self.accept()


class BrowserPage(QWebEnginePage):
    def __init__(self, window, profile, parent=None):
        super().__init__(profile, parent)
        self.browser_window = window

    def createWindow(self, _type):
        return self.browser_window.add_tab(HOME_URL, "Новая вкладка").page()


class BrowserTab(QWebEngineView):
    def __init__(self, window, profile):
        super().__init__()
        self.is_loading = False
        self.setPage(BrowserPage(window, profile, self))


class DrimfBrowser(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.db = DrimfDB()
        self.downloads = load_json(DOWNLOADS_FILE, [])
        self.settings = merge_settings(load_json(SETTINGS_FILE, {}))

        self.profile = QWebEngineProfile("DrimfProfile", self)
        self.profile.setPersistentStoragePath(PROFILE_DIR)
        self.profile.setCachePath(CACHE_DIR)
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.interceptor = DrimfInterceptor(self)
        self.profile.setUrlRequestInterceptor(self.interceptor)
        self.profile.downloadRequested.connect(self.on_download_requested)

        ps = self.profile.settings()
        ps.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        ps.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        ps.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)

        self.resize(max(860, int(self.settings["width"])), max(620, int(self.settings["height"])))

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.toolbar = QWidget()
        nav = QHBoxLayout(self.toolbar)
        nav.setContentsMargins(8, 6, 8, 6)
        nav.setSpacing(5)

        self.btn_back = QPushButton("←")
        self.btn_fwd = QPushButton("→")
        self.btn_reload = QPushButton("↻")
        self.btn_home = QPushButton("⌂")
        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText("Поиск в базе Drimf или адрес…")
        self.btn_search = QPushButton("⌕")
        self.btn_bookmark = QPushButton("☆")
        self.btn_newtab = QPushButton("+")

        self.opt_buttons = {
            "mute": QPushButton("🔊"),
            "ai": QPushButton("AI"),
            "dyno": QPushButton("⚡ Dyno"),
            "tools": QPushButton("Инструменты"),
            "history": QPushButton("История"),
            "downloads": QPushButton("Загрузки"),
        }
        self.badge = QLabel()

        self.engine_box = QComboBox()
        for lbl, key in (("Drimf DB", "drimf"), ("Яндекс", "yandex"), ("DuckDuckGo", "duckduckgo"), ("Google", "google")):
            self.engine_box.addItem(lbl, key)

        self.theme_box = QComboBox()
        for lbl, key in (("Чёрная OLED", "dark"), ("Белая", "light")):
            self.theme_box.addItem(lbl, key)

        self.btn_settings = QPushButton("⚙ Настройки")

        for w in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_home, self.url_bar, self.btn_search, self.btn_bookmark, self.btn_newtab):
            nav.addWidget(w)
        for key in ("mute", "ai", "dyno", "tools", "history", "downloads"):
            nav.addWidget(self.opt_buttons[key])
        nav.addWidget(self.badge)
        nav.addWidget(self.engine_box)
        nav.addWidget(self.theme_box)
        nav.addWidget(self.btn_settings)

        self.progress = QProgressBar()
        self.progress.setMaximumHeight(3)
        self.progress.setTextVisible(False)
        self.progress.hide()

        self.bm_scroll = QScrollArea()
        self.bm_scroll.setWidgetResizable(True)
        self.bm_scroll.setMaximumHeight(34)
        self.bm_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bm_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bm_container = QWidget()
        self.bm_layout = QHBoxLayout(self.bm_container)
        self.bm_layout.setContentsMargins(8, 2, 8, 2)
        self.bm_layout.setSpacing(6)
        self.bm_scroll.setWidget(self.bm_container)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.on_tab_changed)

        main_layout.addWidget(self.toolbar)
        main_layout.addWidget(self.progress)
        main_layout.addWidget(self.bm_scroll)
        main_layout.addWidget(self.tabs)

        self.ai_dock = DrimfAIDock(self)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.ai_dock)
        self.ai_dock.hide()
        self.hw_overlay = HardwareOverlay(central)

        self.btn_back.clicked.connect(lambda: self.current_browser() and self.current_browser().back())
        self.btn_fwd.clicked.connect(lambda: self.current_browser() and self.current_browser().forward())
        self.btn_reload.clicked.connect(self.reload_or_stop)
        self.btn_home.clicked.connect(lambda: self.open_target(self.current_browser(), HOME_URL))
        self.url_bar.returnPressed.connect(self.navigate_to_url)
        self.btn_search.clicked.connect(self.navigate_to_url)
        self.btn_bookmark.clicked.connect(self.toggle_bookmark)
        self.btn_newtab.clicked.connect(lambda: self.add_tab(HOME_URL, "Табло Drimf"))
        self.btn_settings.clicked.connect(self.open_settings_dialog)

        self.opt_buttons["mute"].clicked.connect(self.toggle_mute)
        self.opt_buttons["ai"].clicked.connect(self.toggle_ai_dock)
        self.opt_buttons["dyno"].clicked.connect(self.hw_overlay.toggle_animated)
        self.opt_buttons["tools"].clicked.connect(self.open_tools_menu)
        self.opt_buttons["history"].clicked.connect(self.show_history)
        self.opt_buttons["downloads"].clicked.connect(self.show_downloads)

        self.engine_box.currentIndexChanged.connect(self.on_quick_engine_change)
        self.theme_box.currentIndexChanged.connect(self.on_quick_theme_change)

        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(lambda: self.add_tab(HOME_URL, "Табло Drimf"))
        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(lambda: self.close_tab(self.tabs.currentIndex()))
        QShortcut(QKeySequence("Ctrl+L"), self).activated.connect(lambda: (self.url_bar.setFocus(), self.url_bar.selectAll()))
        QShortcut(QKeySequence("Ctrl+J"), self).activated.connect(self.toggle_ai_dock)
        QShortcut(QKeySequence("Ctrl+,"), self).activated.connect(self.open_settings_dialog)

        self.apply_settings()
        self.restore_session()

    def open_settings_dialog(self):
        SettingsDialog(self).exec()

    def on_quick_engine_change(self):
        self.settings["engine"] = self.engine_box.currentData()
        save_json(SETTINGS_FILE, self.settings)
        cur = self.current_browser()
        if cur and cur.url().toString() == HOME_URL:
            self.open_target(cur, HOME_URL)

    def on_quick_theme_change(self):
        self.settings["theme"] = self.theme_box.currentData()
        save_json(SETTINGS_FILE, self.settings)
        self.apply_settings()

    def apply_settings(self):
        key = self.settings["theme"]
        t = THEMES[key]
        self.interceptor.block_ads = bool(self.settings["block_ads"])

        icon_path = icon_path_for_preset(self.settings.get("icon_preset", "drimf_pulse"))
        if icon_path:
            ico = QIcon(icon_path)
            self.setWindowIcon(ico)
            QApplication.setWindowIcon(ico)

        self.badge.setText(t["badge"])
        self.btn_reload.setText("✕" if (self.current_browser() and self.current_browser().is_loading) else "↻")
        self.hw_overlay.apply_accent(t["bg"], t["border"], t["accent"], t["text"])
        self.ai_dock.apply_theme_colors(t["accent"], t["border"], t["bar"])

        tb = self.settings["toolbar_buttons"]
        for k, btn in self.opt_buttons.items():
            btn.setVisible(bool(tb.get(k, False)))
        self.badge.setVisible(bool(self.settings["show_badge"]))
        self.engine_box.setVisible(bool(self.settings["show_engine_box"]))
        self.theme_box.setVisible(bool(self.settings["show_theme_box"]))
        self.bm_scroll.setVisible(bool(self.settings["show_bookmarks_bar"]))

        self.engine_box.blockSignals(True)
        if (i := self.engine_box.findData(self.settings["engine"])) != -1:
            self.engine_box.setCurrentIndex(i)
        self.engine_box.blockSignals(False)

        self.theme_box.blockSignals(True)
        if (i := self.theme_box.findData(key)) != -1:
            self.theme_box.setCurrentIndex(i)
        self.theme_box.blockSignals(False)

        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background:{t['bg']}; color:{t['text']}; font-family:'Segoe UI',sans-serif; font-size:13px; }}
            QPushButton {{ background:{t['btn']}; color:{t['btn_text']}; border:1px solid {t['border']}; border-radius:6px; padding:5px 9px; font-weight:700; }}
            QPushButton:hover {{ background:{t['btn_hover']}; }}
            QPushButton[bookmarkBtn="true"] {{ padding:2px 8px; font-size:12px; font-weight:400; }}
            QLineEdit {{ background:{t['input']}; color:{t['text']}; border:1px solid {t['border']}; border-radius:6px; padding:5px 10px; }}
            QComboBox {{ background:{t['btn']}; color:{t['btn_text']}; border:1px solid {t['border']}; border-radius:6px; padding:4px 8px; font-weight:700; }}
            QTabBar::tab {{ background:{t['bar']}; color:{t['text']}; padding:6px 14px; border-right:1px solid {t['border']}; }}
            QTabBar::tab:selected {{ background:{t['accent']}; color:#fff; font-weight:700; }}
            QProgressBar {{ background:{t['bar']}; border:none; }}
            QProgressBar::chunk {{ background:{t['accent']}; }}
            QScrollArea {{ background:{t['bar']}; border-bottom:1px solid {t['border']}; }}
            QLabel {{ color:{t['accent']}; font-weight:700; padding:0 4px; }}
        """)
        self.refresh_bookmarks_bar()
        cur = self.current_browser()
        if cur and cur.url().toString() == HOME_URL:
            self.open_target(cur, HOME_URL)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "hw_overlay"):
            self.hw_overlay.reposition()

    def toggle_ai_dock(self):
        if self.ai_dock.isVisible():
            self.ai_dock.hide()
        else:
            self.ai_dock.show(); self.ai_dock.raise_(); self.ai_dock.check_provider()

    def current_browser(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, BrowserTab) else None

    def add_tab(self, url=HOME_URL, label="Новая вкладка"):
        b = BrowserTab(self, self.profile)
        idx = self.tabs.addTab(b, label)
        self.tabs.setCurrentIndex(idx)
        b.loadStarted.connect(lambda br=b: self.on_load_started(br))
        b.urlChanged.connect(lambda qurl, br=b: self.on_url_changed(qurl, br))
        b.titleChanged.connect(lambda title, br=b: self.on_title_changed(title, br))
        b.iconChanged.connect(lambda icon, br=b: self.on_icon_changed(icon, br))
        b.loadProgress.connect(lambda p, br=b: self.on_load_progress(p, br))
        b.loadFinished.connect(lambda ok, br=b: self.on_load_finished(ok, br))
        self.open_target(b, url)
        return b

    def open_target(self, browser, target: str):
        if not browser:
            return
        if target in (HOME_URL, "about:blank"):
            wp = resolve_wallpaper_uri(self.settings)
            browser.setHtml(build_home_html(self.settings["theme"], self.db.list_bookmarks(8), self.settings["engine"], wp), QUrl(HOME_URL))
        elif target == SETTINGS_URL:
            self.open_settings_dialog()
        elif target.startswith(SEARCH_PREFIX):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(target).query).get("q", [""])[0]
            self.open_search_page(browser, q)
        else:
            browser.setUrl(QUrl(target))

    def open_search_page(self, browser, query: str):
        q = query.strip()
        low = q.lower()
        if low.startswith("!ai "):
            self.ai_dock.show(); self.ai_dock.raise_(); self.ai_dock.ask_ai(q[4:].strip())
            return
        for prefix, tpl in (
            ("!ya ", "https://ya.ru/search/?text={}"),
            ("!ddg ", "https://duckduckgo.com/?q={}"),
            ("!google ", "https://www.google.com/search?q={}"),
            ("!yt ", "https://www.youtube.com/results?search_query={}"),
            ("!gh ", "https://github.com/search?q={}"),
        ):
            if low.startswith(prefix):
                browser.setUrl(QUrl(tpl.format(urllib.parse.quote(q[len(prefix):].strip()))))
                return
        if low.startswith("!calc "):
            res = safe_calc(q[6:])
            browser.setHtml(f"<html><body style='background:#0b0b0d;color:#fff;padding:40px'><h2>Drimf Calc</h2><p style='font-size:32px'>{res}</p></body></html>", QUrl(HOME_URL))
            return
        results = self.db.search(q, 30)
        browser.setHtml(build_search_html(q, results, self.settings["theme"], self.settings["engine"]), QUrl(f"{SEARCH_PREFIX}?q={urllib.parse.quote(q)}"))

    def close_tab(self, idx: int):
        if idx < 0 or self.tabs.count() <= 1:
            return
        w = self.tabs.widget(idx)
        self.tabs.removeTab(idx)
        if w:
            w.stop(); w.deleteLater()

    def reload_or_stop(self):
        b = self.current_browser()
        if not b:
            return
        u = b.url().toString()
        if u == HOME_URL or u.startswith(SEARCH_PREFIX):
            self.open_target(b, u)
        elif b.is_loading:
            b.stop()
        else:
            b.reload()

    def navigate_to_url(self):
        b = self.current_browser()
        if not b:
            return
        text = self.url_bar.text().strip()
        if not text:
            return
        if text in (HOME_URL, SETTINGS_URL):
            self.open_target(b, text)
        elif text.startswith(("http://", "https://", "file://")):
            b.setUrl(QUrl(text))
        elif text.startswith("localhost") or ("." in text and " " not in text):
            b.setUrl(QUrl(("http://" if text.startswith("localhost") else "https://") + text))
        else:
            self.open_search_page(b, text)

    def toggle_mute(self):
        b = self.current_browser()
        if b:
            muted = not b.page().isAudioMuted()
            b.page().setAudioMuted(muted)
            self.opt_buttons["mute"].setText("🔇" if muted else "🔊")

    def open_tools_menu(self):
        menu = QMenu(self)
        act_tr = menu.addAction("Перевести страницу (Яндекс Переводчик)")
        act_notes = menu.addAction("Заметки Drimf")
        act_shot = menu.addAction("Скриншот вкладки")
        act_cfg = menu.addAction("Открыть настройки (Ctrl+,)")
        chosen = menu.exec(self.opt_buttons["tools"].mapToGlobal(self.opt_buttons["tools"].rect().bottomLeft()))
        b = self.current_browser()
        if chosen == act_tr and b and b.url().toString().startswith("http"):
            b.setUrl(QUrl("https://translate.yandex.ru/translate?url=" + urllib.parse.quote(b.url().toString())))
        elif chosen == act_notes:
            self.show_notes()
        elif chosen == act_shot and b:
            path, _ = QFileDialog.getSaveFileName(self, "Скриншот", "drimf_shot.png", "PNG (*.png)")
            if path:
                b.grab().save(path, "PNG")
        elif chosen == act_cfg:
            self.open_settings_dialog()

    def export_profile(self):
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт базы Drimf", "drimf_db_backup.json", "JSON (*.json)")
        if path:
            save_json(path, {
                "version": APP_VERSION,
                "bookmarks": self.db.list_bookmarks(500),
                "pages": self.db.list_history(500),
                "settings": self.settings,
            })

    def show_notes(self):
        dlg = QDialog(self); dlg.setWindowTitle("Заметки Drimf"); dlg.resize(520, 360)
        lay = QVBoxLayout(dlg); area = QTextEdit()
        if os.path.exists(NOTES_FILE):
            with open(NOTES_FILE, "r", encoding="utf-8") as f:
                area.setPlainText(f.read())
        btn = QPushButton("Сохранить")
        btn.clicked.connect(lambda: (open(NOTES_FILE, "w", encoding="utf-8").write(area.toPlainText()), dlg.accept()))
        lay.addWidget(area); lay.addWidget(btn); dlg.exec()

    def on_load_started(self, b):
        b.is_loading = True
        if b == self.current_browser():
            self.btn_reload.setText("✕")

    def on_url_changed(self, qurl, b):
        if b == self.current_browser():
            s = qurl.toString()
            self.url_bar.setText("" if s == HOME_URL else s)
            self.update_bookmark_star(s)
            self.opt_buttons["mute"].setText("🔇" if b.page().isAudioMuted() else "🔊")

    def on_tab_changed(self, idx):
        b = self.tabs.widget(idx)
        if isinstance(b, BrowserTab):
            s = b.url().toString()
            self.url_bar.setText("" if s == HOME_URL else s)
            self.update_bookmark_star(s)
            self.btn_reload.setText("✕" if b.is_loading else "↻")
            self.progress.setVisible(b.is_loading)

    def on_title_changed(self, title, b):
        idx = self.tabs.indexOf(b)
        if idx != -1:
            self.tabs.setTabText(idx, (title[:18] + "…") if len(title) > 18 else (title or "Вкладка"))

    def on_icon_changed(self, icon, b):
        idx = self.tabs.indexOf(b)
        if idx != -1:
            self.tabs.setTabIcon(idx, icon)

    def on_load_progress(self, p, b):
        if b == self.current_browser():
            self.progress.setValue(p)
            self.progress.setVisible(0 < p < 100)

    def on_load_finished(self, ok, b):
        b.is_loading = False
        if b == self.current_browser():
            self.progress.hide()
            self.btn_reload.setText("↻")
        if ok and (u := b.url().toString()).startswith("http"):
            title = b.title() or u
            b.page().toPlainText(lambda txt, url=u, t=title: self.db.index_page(url, t, re.sub(r"\s+", " ", txt)[:400]))

    def update_bookmark_star(self, url):
        self.btn_bookmark.setText("★" if self.db.is_bookmarked(url) else "☆")

    def toggle_bookmark(self):
        b = self.current_browser()
        if not b or not (u := b.url().toString()).startswith("http"):
            return
        if self.db.is_bookmarked(u):
            self.db.remove_bookmark(u)
        else:
            self.db.add_bookmark(u, (b.title() or u)[:24])
        self.update_bookmark_star(u)
        self.refresh_bookmarks_bar()

    def refresh_bookmarks_bar(self):
        while self.bm_layout.count():
            w = self.bm_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        for bm in self.db.list_bookmarks(24):
            btn = QPushButton(bm.get("title") or bm["url"])
            btn.setProperty("bookmarkBtn", True)
            btn.clicked.connect(lambda _=False, u=bm["url"]: self.current_browser() and self.current_browser().setUrl(QUrl(u)))
            self.bm_layout.addWidget(btn)
        self.bm_layout.addStretch()

    def show_history(self):
        dlg = QDialog(self); dlg.setWindowTitle("История (Drimf DB)"); dlg.resize(620, 400)
        lay = QVBoxLayout(dlg); lst = QListWidget()
        for e in self.db.list_history(200):
            it = QListWidgetItem(f"[{e.get('last_visit','')}] {e.get('title') or e['url']} — {e['url']}")
            it.setData(Qt.ItemDataRole.UserRole, e["url"])
            lst.addItem(it)
        lst.itemDoubleClicked.connect(lambda it: (self.add_tab(it.data(Qt.ItemDataRole.UserRole), "Вкладка"), dlg.accept()))
        btn_clr = QPushButton("Очистить базу страниц")
        btn_clr.clicked.connect(lambda: (self.db.clear_history(), lst.clear()))
        lay.addWidget(lst); lay.addWidget(btn_clr); dlg.exec()

    def on_download_requested(self, download):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить", download.suggestedFileName() or "file")
        if not path:
            download.cancel(); return
        folder, fn = os.path.split(path)
        download.setDownloadDirectory(folder); download.setDownloadFileName(fn); download.accept()
        self.downloads.insert(0, {"name": fn, "path": path, "status": "Скачивается…"})
        save_json(DOWNLOADS_FILE, self.downloads[:100])

    def show_downloads(self):
        dlg = QDialog(self); dlg.setWindowTitle("Загрузки"); dlg.resize(540, 320)
        lay = QVBoxLayout(dlg); lst = QListWidget()
        for d in self.downloads:
            lst.addItem(f"{d['name']} — {d['status']}")
        lay.addWidget(lst); dlg.exec()

    def save_session(self):
        tabs = [{"url": w.url().toString() or HOME_URL, "title": self.tabs.tabText(i)}
                for i in range(self.tabs.count()) if isinstance(w := self.tabs.widget(i), BrowserTab)]
        save_json(SESSION_FILE, {"active": self.tabs.currentIndex(), "tabs": tabs})

    def restore_session(self):
        sess = load_json(SESSION_FILE, {})
        tabs = sess.get("tabs") if isinstance(sess, dict) else None
        if not tabs:
            self.add_tab(HOME_URL, "Табло Drimf"); return
        for item in tabs:
            if isinstance(item, dict) and item.get("url"):
                self.add_tab(item["url"], item.get("title") or "Вкладка")
        active = int(sess.get("active", 0) or 0)
        if 0 <= active < self.tabs.count():
            self.tabs.setCurrentIndex(active)

    def closeEvent(self, event):
        self.hw_overlay.timer.stop()
        self.ai_dock.stop_worker()
        self.save_session()
        if not self.isMaximized() and not self.isFullScreen():
            self.settings["width"], self.settings["height"] = self.width(), self.height()
        save_json(SETTINGS_FILE, self.settings)
        for i in range(self.tabs.count()):
            if isinstance(w := self.tabs.widget(i), BrowserTab):
                w.stop(); w.deleteLater()
        self.db.close()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = DrimfBrowser()
    win.show()
    sys.exit(app.exec())
