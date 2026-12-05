# -*- coding: utf-8 -*-
"""
Stenka — Telegram-бот «стенка» (анонимная лента постов в ЛС).

Запуск:
    pip install -U aiogram
    BOT_TOKEN=123:ABC python stenka_bot.py

Переменные окружения:
    BOT_TOKEN  — токен бота (обязательно)
    DB_PATH    — путь к базе SQLite (по умолчанию stenka.db)

Премиум-эмодзи в кнопках (icon_custom_emoji_id) и цветные кнопки (style) —
функции Bot API 9.4. Они передаются как есть, поэтому работают даже если
в aiogram ещё нет явных полей (модели aiogram принимают дополнительные поля).
"""
import asyncio
import html
import io
import json
import logging
import os
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramRetryAfter)
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BufferedInputFile, CallbackQuery, ChatMemberUpdated,
                           InlineKeyboardButton, InlineKeyboardMarkup, Message,
                           ReplyParameters, User)

# ───────────────────────────── Настройки ─────────────────────────────
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("Не задана переменная окружения BOT_TOKEN")
DB_PATH = os.getenv("DB_PATH", "stenka.db")

ADMINS = {6977407005, 5068550043}
COOLDOWN = 300  # 5 минут между постами
LEVEL_STEPS = [0, 10, 30, 70, 150, 300, 500, 800, 1200, 2000]  # порог для уровней 1..10
POST_TTL_DAYS = 30  # служебные данные старых постов чистятся

ALLOWED_TYPES = {"text", "photo", "video", "audio", "voice", "animation",
                 "video_note", "sticker"}

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Moscow")
except Exception:  # нет tzdata
    TZ = timezone(timedelta(hours=3))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("stenka")

# ───────────────────────────── Эмодзи ─────────────────────────────
ID = {
    "info": "6028435952299413210", "back": "5362072935966195148",
    "trash": "6039522349517115015", "settings": "5904258298764334001",
    "publish": "6028346797368283073", "warn": "5355133243773435190",
    "brick": "5233558825751064616", "tiger": "6030474781864759622",
    "frog": "5882207227997066107", "pic": "5890840627658102916",
    "eye": "5935757052042285202", "dragon": "5890974664997477030",
    "ok": "5938252440926163756", "rhino": "5870998024779468554",
    "check": "5985596818912712352", "cross": "5985346521103604145",
    "user": "5904630315946611415", "cal": "5890937706803894250",
    "crown": "5805553606635559688", "like": "6041720006973067267",
    "dislike": "6041716699848249286",
}
LEVEL_IDS = ["5794164805065514131", "5794085322400733645", "5794280000383358988",
             "5794241397217304511", "5793985348446984682", "5794324702402976226",
             "5793942849745591465", "5793926687783655907", "5793979472931723221",
             "5794375786743995258"]
LEVEL_FALLBACK = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def tge(key: str, fallback: str) -> str:
    return f'<tg-emoji emoji-id="{ID[key]}">{fallback}</tg-emoji>'


def lvl_tg(n: int) -> str:
    n = max(1, min(10, n))
    return f'<tg-emoji emoji-id="{LEVEL_IDS[n - 1]}">{LEVEL_FALLBACK[n - 1]}</tg-emoji>'


E_INFO, E_WARN, E_BRICK = tge("info", "ℹ️"), tge("warn", "⚠️"), tge("brick", "🧱")
E_TIGER, E_FROG, E_PIC = tge("tiger", "🐅"), tge("frog", "🐸"), tge("pic", "🖼️")
E_EYE, E_DRAGON, E_OK = tge("eye", "👁️"), tge("dragon", "🐉"), tge("ok", "✅")
E_RHINO, E_USER, E_CAL = tge("rhino", "🦏"), tge("user", "👤"), tge("cal", "🗓️")
E_CROWN, E_SET = tge("crown", "👑"), tge("settings", "⚙️")


def esc(s) -> str:
    return html.escape(str(s or ""), quote=False)


# ───────────────────────────── Тексты ─────────────────────────────
MAIN_TEXT = (
    f"{E_BRICK} <b>Главное меню Stenka</b>\n\n"
    f"{E_TIGER} Здесь вы можете публиковать любые посты которые не противоречат правилам, "
    f"общаться и делать что угодно.\n\n"
    f"{E_FROG} После создания поста он появляется у всех в личных сообщениях"
)
RULES_TEXT = (
    f"{E_WARN} <b>Правила использования бота</b>\n\n"
    f"{E_PIC} Разрешены такие медиа как: текст, фото, видео, музыка, голосовые сообщения, "
    f"gif, кружки и несколько других. Запрещены файлы, опросы и геопозиции.\n\n"
    f"{E_EYE} Запрещено 18+ в любом виде, оголённые участки кожи в интимных местах и прочее.\n\n"
    f"{tge('dragon', '🐉')} Запрещено неадекватное поведение, оскорбления, религия, политика, "
    f"ЛГБТ пропаганда. Нельзя публиковать личные данные и тому подобное. "
    f"За нарушения предусмотрен вечный или временный бан.\n\n"
    f"{E_OK} Разрешено присылать безопасные реферальные ссылки без обязательств что-то "
    f"оплачивать и прочее. Возможен пиар личных каналов без продаж, платных подписок и "
    f"прочих платных услуг. Юзернеймы в постах указывать можно."
)
NAME_TEXT = (
    f"{E_RHINO} Ваше имя в постах берется из вашего телеграм профиля, также вы можете "
    f"разрешить показать ваш юзернейм или дату рождения (если есть). "
    f"По умолчанию все выключено."
)
FORBIDDEN_TEXT = (
    f"{E_WARN} Пост содержит запрещённый для публикации материал "
    f"(Например файл или геопозиция). Попробуйте отправить что-то другое."
)
ALBUM_TEXT = (f"{E_WARN} Альбомы не поддерживаются. Отправьте медиа по одному — "
              f"каждый пост публикуется отдельно.")
READY_TEXT = (
    f"{E_OK} Пост готов к публикации. Нажмите кнопку снизу чтобы отправить его в стенку.\n\n"
    f"{E_WARN} Пост не сохраняется в базу данных ради безопасности пользователей. "
    f"После публикации вы сможете удалить свой пост. Публиковать можно раз в 5 минут."
)
WARN_CULPRIT = (f"{E_INFO} На вас поступило предупреждение. Пожалуйста, выбирайте контент "
                f"лучше или вскоре придется вас забанить.")
WARN_REPORTER = (f"{E_INFO} Пожалуйста, не оставляйте жалоб просто так или вы рискуете "
                 f"уйти в бан.")
BANNED_TEXT = f"{E_WARN} Вы заблокированы в боте за нарушение правил."


# ───────────────────────────── База данных ─────────────────────────────
TABLES = ["users", "posts", "deliveries", "reactions", "reports", "report_msgs"]
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    user_id INTEGER PRIMARY KEY,
    name TEXT DEFAULT '',
    username TEXT DEFAULT '',
    show_name INTEGER DEFAULT 0,
    show_username INTEGER DEFAULT 0,
    show_birth INTEGER DEFAULT 0,
    posts INTEGER DEFAULT 0,
    next_post_at REAL DEFAULT 0,
    ban INTEGER DEFAULT 0,
    restrict_until REAL DEFAULT 0,
    warns INTEGER DEFAULT 0,
    blocked INTEGER DEFAULT 0,
    started INTEGER DEFAULT 0,
    joined REAL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS posts(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author_id INTEGER,
    created REAL,
    kind TEXT DEFAULT 'post',
    deleted INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS deliveries(
    post_id INTEGER,
    user_id INTEGER,
    message_id INTEGER,
    header_id INTEGER DEFAULT 0,
    PRIMARY KEY(post_id, user_id)
);
CREATE TABLE IF NOT EXISTS reactions(
    post_id INTEGER,
    user_id INTEGER,
    value INTEGER,
    PRIMARY KEY(post_id, user_id)
);
CREATE TABLE IF NOT EXISTS reports(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER,
    reporter_id INTEGER,
    culprit_id INTEGER,
    created REAL,
    log TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS report_msgs(
    report_id INTEGER,
    admin_id INTEGER,
    message_id INTEGER,
    PRIMARY KEY(report_id, admin_id)
);
CREATE INDEX IF NOT EXISTS idx_deliv_post ON deliveries(post_id);
CREATE INDEX IF NOT EXISTS idx_react_post ON reactions(post_id);
CREATE INDEX IF NOT EXISTS idx_users_username ON users(lower(username));
"""

_lock = threading.RLock()
_db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
_db.row_factory = sqlite3.Row
_db.execute("PRAGMA journal_mode=WAL")
_db.executescript(SCHEMA)


def q(sql: str, args=()):
    with _lock:
        return _db.execute(sql, args).fetchall()


def q1(sql: str, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def x(sql: str, args=()) -> int:
    with _lock:
        return _db.execute(sql, args).lastrowid


def upsert_user(u: User):
    name = (u.first_name or "") + (f" {u.last_name}" if u.last_name else "")
    uname = u.username or ""
    row = q1("SELECT * FROM users WHERE user_id=?", (u.id,))
    if row is None:
        x("INSERT INTO users(user_id,name,username,started,joined) VALUES(?,?,?,1,?)",
          (u.id, name, uname, time.time()))
    else:
        x("UPDATE users SET name=?, username=?, started=1, blocked=0 WHERE user_id=?",
          (name, uname, u.id))
    return q1("SELECT * FROM users WHERE user_id=?", (u.id,))


def get_user(uid: int):
    return q1("SELECT * FROM users WHERE user_id=?", (uid,))


def export_db() -> str:
    out = {}
    with _lock:
        for t in TABLES:
            out[t] = [dict(r) for r in _db.execute(f"SELECT * FROM {t}").fetchall()]
    return json.dumps({"version": 1, "exported": time.time(), "tables": out},
                      ensure_ascii=False, indent=1)


def import_db(data: dict) -> dict:
    counts = {}
    tables = data.get("tables", {})
    with _lock:
        _db.execute("BEGIN")
        try:
            for t in TABLES:
                rows = tables.get(t) or []
                cols = [r[1] for r in _db.execute(f"PRAGMA table_info({t})")]
                n = 0
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    keys = [k for k in row if k in cols]
                    if not keys:
                        continue
                    _db.execute(
                        f"INSERT OR REPLACE INTO {t}({','.join(keys)}) "
                        f"VALUES({','.join('?' * len(keys))})",
                        [row[k] for k in keys])
                    n += 1
                counts[t] = n
            _db.execute("COMMIT")
        except Exception:
            _db.execute("ROLLBACK")
            raise
    return counts


# ───────────────────────────── Утилиты ─────────────────────────────
bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML,
                                              link_preview_is_disabled=True))
TASKS: set = set()
PENDING: dict = {}          # user_id -> {"src": msg_id, "ready": msg_id}  (только в памяти)
REFRESH: dict = {}          # post_id -> task (обновление реакций)
_seen_groups: dict = {}
_sem = asyncio.Semaphore(25)


def spawn(coro):
    t = asyncio.create_task(coro)
    TASKS.add(t)
    t.add_done_callback(TASKS.discard)
    return t


async def limited(factory):
    """Вызов API с ограничением скорости (массовые рассылки) и обработкой flood-wait."""
    async with _sem:
        for _ in range(4):
            try:
                res = await factory()
                await asyncio.sleep(0.8)
                return res
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after + 0.5)
        return await factory()


def level_of(posts: int) -> int:
    lvl = 1
    for i, step in enumerate(LEVEL_STEPS, start=1):
        if posts >= step:
            lvl = i
    return lvl


def plural(n: int, forms) -> str:
    n = abs(n) % 100
    if 11 <= n <= 19:
        return forms[2]
    n %= 10
    return forms[0] if n == 1 else forms[1] if 2 <= n <= 4 else forms[2]


def fmt_left(sec: float) -> str:
    sec = max(0, int(sec + 0.999))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_dt(ts: float) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%d.%m.%Y %H:%M")


def fmt_secs(sec: int) -> str:
    d, rem = divmod(int(sec), 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    parts = []
    if d:
        parts.append(f"{d} д")
    if h:
        parts.append(f"{h} ч")
    if m or not parts:
        parts.append(f"{m} мин")
    return " ".join(parts)


def parse_duration(s: str) -> Optional[int]:
    m = re.fullmatch(r"\s*(\d+)\s*([a-zа-я]*)\s*", (s or "").lower())
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    mult = 60
    if unit:
        c = unit[0]
        if c in "hч":
            mult = 3600
        elif c in "dд":
            mult = 86400
        elif c in "wн":
            mult = 604800
        elif c in "mм":
            mult = 60
        else:
            return None
    return n * mult if n > 0 else None


def ulink(uid: int) -> str:
    r = get_user(uid)
    link = f'<a href="tg://openmessage?user_id={uid}">{uid}</a>'
    if r is None:
        return f"({link})"
    who = f"@{esc(r['username'])}" if r["username"] else esc(r["name"] or "Без имени")
    return f"{who} ({link})"


def status_of(uid: int) -> str:
    r = get_user(uid)
    if r is None:
        return "—"
    parts = []
    if r["ban"]:
        parts.append("🚫 бан")
    if r["restrict_until"] > time.time():
        parts.append(f"⏳ ограничен до {fmt_dt(r['restrict_until'])}")
    parts.append(f"предупреждений: {r['warns']}")
    return ", ".join(parts)


def block_reason(u) -> Optional[str]:
    if u["user_id"] in ADMINS:
        return None
    now = time.time()
    if u["restrict_until"] > now:
        return f"Вам ограничена публикация до {fmt_dt(u['restrict_until'])}."
    if u["next_post_at"] > now:
        return f"До следующей публикации поста осталось {fmt_left(u['next_post_at'] - now)}"
    return None


# ───────────────────────────── Клавиатуры ─────────────────────────────
def btn(text: str, cb: str, icon: str = None, style: str = None) -> InlineKeyboardButton:
    kwargs = {}
    if icon:
        kwargs["icon_custom_emoji_id"] = ID[icon]
    if style:
        kwargs["style"] = style  # primary (синяя) / success (зелёная) / danger (красная)
    return InlineKeyboardButton(text=text, callback_data=cb, **kwargs)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


def back_btn(cb: str = "menu:main") -> InlineKeyboardButton:
    return btn("Назад", cb, icon="back")


def kb_main():
    return kb([btn("Уровень", "menu:level", icon="crown")],
              [btn("Имя", "menu:name", icon="rhino")],
              [btn("Правила", "menu:rules", icon="warn")])


def kb_name(u):
    def mark(v):
        return "☑️" if v else "❌"
    return kb(
        [btn(f"Имя {mark(u['show_name'])}", "tg:name", icon="user",
             style="success" if u["show_name"] else None)],
        [btn(f"Юзернейм {mark(u['show_username'])}", "tg:username", icon="rhino",
             style="success" if u["show_username"] else None)],
        [btn(f"Дата рождения {mark(u['show_birth'])}", "tg:birth", icon="cal",
             style="success" if u["show_birth"] else None)],
        [back_btn()])


def kb_publish():
    return kb([btn("Опубликовать", "pub", icon="publish", style="primary")])


def role_of(uid: int, author_id: int) -> str:
    if uid == author_id:
        return "author"
    return "admin" if uid in ADMINS else "user"


def post_kb(pid: int, likes: int, dislikes: int, role: str, mine: Optional[int] = None):
    rows = [[
        btn(str(likes), f"r:{pid}:1", icon="like", style="success" if mine == 1 else None),
        btn(str(dislikes), f"r:{pid}:-1", icon="dislike",
            style="danger" if mine == -1 else None),
    ]]
    if role in ("user", "admin"):
        rows.append([btn("Пожаловаться", f"rep:{pid}", icon="warn", style="primary")])
    if role in ("author", "admin"):
        rows.append([btn("Удалить", f"del:{pid}", icon="trash", style="danger")])
    return kb(*rows)


# ───────────────────────────── Рассылка и посты ─────────────────────────────
async def deliver(pid: int, uid: int, author_id: int, src_chat: int, src_msg: int,
                  header: Optional[str], with_kb: bool) -> bool:
    hid = 0
    try:
        if header:
            h = await limited(lambda: bot.send_message(uid, header))
            hid = h.message_id
        kwargs = {}
        if hid:
            kwargs["reply_parameters"] = ReplyParameters(message_id=hid,
                                                         allow_sending_without_reply=True)
        if with_kb:
            kwargs["reply_markup"] = post_kb(pid, 0, 0, role_of(uid, author_id))
        res = await limited(lambda: bot.copy_message(uid, src_chat, src_msg, **kwargs))
        x("INSERT OR REPLACE INTO deliveries(post_id,user_id,message_id,header_id) "
          "VALUES(?,?,?,?)", (pid, uid, res.message_id, hid))
        return True
    except TelegramForbiddenError:
        x("UPDATE users SET blocked=1 WHERE user_id=?", (uid,))
    except TelegramAPIError as e:
        log.warning("deliver to %s failed: %s", uid, e)
    if hid:
        try:
            await bot.delete_message(uid, hid)
        except TelegramAPIError:
            pass
    return False


async def broadcast(pid: int, author_id: int, src_chat: int, src_msg: int,
                    header: Optional[str], with_kb: bool):
    uids = [r["user_id"] for r in
            q("SELECT user_id FROM users WHERE ban=0 AND blocked=0 AND started=1")]
    results = await asyncio.gather(
        *(deliver(pid, uid, author_id, src_chat, src_msg, header, with_kb) for uid in uids))
    ok = sum(1 for r in results if r)
    return ok, len(results) - ok


async def build_header(u) -> Optional[str]:
    lines = []
    if u["show_name"] and u["name"]:
        lines.append(f"{E_USER} <b>{esc(u['name'])}</b>")
    if u["show_username"] and u["username"]:
        lines.append(f"{E_RHINO} @{esc(u['username'])}")
    if u["show_birth"]:
        try:
            chat = await bot.get_chat(u["user_id"])
            b = getattr(chat, "birthdate", None)
            if b:
                s = f"{b.day:02d}.{b.month:02d}" + (f".{b.year}" if getattr(b, "year", None) else "")
                lines.append(f"{E_CAL} {s}")
        except TelegramAPIError:
            pass
    return "\n".join(lines) or None


async def safe_delete(chat_id: int, msg_id: int):
    try:
        await bot.delete_message(chat_id, msg_id)
    except TelegramAPIError:
        pass


async def delete_post(pid: int):
    x("UPDATE posts SET deleted=1 WHERE id=?", (pid,))
    rows = q("SELECT user_id,message_id,header_id FROM deliveries WHERE post_id=?", (pid,))

    async def one(r):
        for mid in (r["message_id"], r["header_id"]):
            if mid:
                try:
                    await limited(lambda m=mid: bot.delete_message(r["user_id"], m))
                except TelegramAPIError:
                    pass

    await asyncio.gather(*(one(r) for r in rows))
    x("DELETE FROM deliveries WHERE post_id=?", (pid,))
    x("DELETE FROM reactions WHERE post_id=?", (pid,))


async def refresh_post(pid: int):
    post = q1("SELECT * FROM posts WHERE id=?", (pid,))
    if not post or post["deleted"]:
        return
    rx = {r["user_id"]: r["value"] for r in
          q("SELECT user_id,value FROM reactions WHERE post_id=?", (pid,))}
    likes = sum(1 for v in rx.values() if v == 1)
    dislikes = sum(1 for v in rx.values() if v == -1)
    rows = q("SELECT user_id,message_id FROM deliveries WHERE post_id=?", (pid,))

    async def one(r):
        markup = post_kb(pid, likes, dislikes, role_of(r["user_id"], post["author_id"]),
                         rx.get(r["user_id"]))
        try:
            await limited(lambda: bot.edit_message_reply_markup(
                chat_id=r["user_id"], message_id=r["message_id"], reply_markup=markup))
        except TelegramAPIError:
            pass

    await asyncio.gather(*(one(r) for r in rows))


def schedule_refresh(pid: int):
    if pid in REFRESH:
        return

    async def job():
        await asyncio.sleep(3)
        REFRESH.pop(pid, None)
        await refresh_post(pid)

    REFRESH[pid] = spawn(job())


async def notify(uid: int, text: str):
    try:
        await bot.send_message(uid, text)
    except TelegramAPIError:
        pass


async def punish(uid: int, act: str, secs: int = 0, who: str = "culprit") -> str:
    """Применяет наказание, уведомляет пользователя, возвращает описание для лога."""
    now = time.time()
    if act == "ban":
        x("UPDATE users SET ban=1 WHERE user_id=?", (uid,))
        await notify(uid, BANNED_TEXT)
        return "забанил навсегда"
    if act == "unban":
        x("UPDATE users SET ban=0, restrict_until=0 WHERE user_id=?", (uid,))
        await notify(uid, f"{E_OK} Ограничения сняты. Вы снова можете пользоваться ботом.")
        return "снял бан и ограничения"
    if act == "res":
        if secs <= 0:
            x("UPDATE users SET restrict_until=0 WHERE user_id=?", (uid,))
            return "снял ограничение публикации"
        x("UPDATE users SET restrict_until=? WHERE user_id=?", (now + secs, uid))
        await notify(uid, f"{E_WARN} Вам ограничена публикация до {fmt_dt(now + secs)}.")
        return f"ограничил публикацию на {fmt_secs(secs)}"
    if act == "warn":
        x("UPDATE users SET warns=warns+1 WHERE user_id=?", (uid,))
        await notify(uid, WARN_CULPRIT if who == "culprit" else WARN_REPORTER)
        return "выдал предупреждение"
    if act == "timer":
        if secs <= 0:
            x("UPDATE users SET next_post_at=0 WHERE user_id=?", (uid,))
            return "сбросил таймер публикации"
        row = get_user(uid)
        base = max(row["next_post_at"] if row else 0, now)
        x("UPDATE users SET next_post_at=? WHERE user_id=?", (base + secs, uid))
        return f"продлил таймер публикации на {fmt_secs(secs)}"
    return "—"


# ───────────────────────────── Middleware ─────────────────────────────
class Guard(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if isinstance(event, Message) and event.chat.type != "private":
            return None
        if isinstance(event, CallbackQuery) and event.message and \
                event.message.chat.type != "private":
            return None
        if user and not user.is_bot:
            row = upsert_user(user)
            if row["ban"] and user.id not in ADMINS:
                if isinstance(event, CallbackQuery):
                    await event.answer("⚠️ Вы заблокированы в боте.", show_alert=True)
                elif isinstance(event, Message):
                    await event.answer(BANNED_TEXT)
                return None
        return await handler(event, data)


# ───────────────────────────── Пользовательские хендлеры ─────────────────────────────
router = Router()
admin_router = Router()
admin_router.message.filter(F.from_user.id.in_(ADMINS))
admin_router.callback_query.filter(F.from_user.id.in_(ADMINS))


async def edit(c: CallbackQuery, text: str, markup=None):
    try:
        await c.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            log.warning("edit failed: %s", e)


@router.message(CommandStart())
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(MAIN_TEXT, reply_markup=kb_main())  # /start сообщение никогда не удаляется


@router.my_chat_member()
async def on_my_chat_member(e: ChatMemberUpdated):
    if e.chat.type != "private":
        return
    blocked = 1 if e.new_chat_member.status in ("kicked", "left") else 0
    x("UPDATE users SET blocked=? WHERE user_id=?", (blocked, e.from_user.id))


@router.callback_query(F.data.startswith("menu:"))
async def cb_menu(c: CallbackQuery):
    section = c.data.split(":", 1)[1]
    u = get_user(c.from_user.id)
    if section == "level":
        lvl = level_of(u["posts"])
        if lvl >= 10:
            left = "Вы достигли максимального уровня."
        else:
            n = LEVEL_STEPS[lvl] - u["posts"]
            left = f"До следующего уровня {n} {plural(n, ('пост', 'поста', 'постов'))}"
        text = (f"{E_CROWN} <b>Мой уровень</b>\n\n"
                f"Текущий уровень: {lvl_tg(lvl)}\n{left}\n\n"
                f"{E_INFO} Уровень поднимается за счёт количества выложенных постов. "
                f"Сбросить его или повысить другими способами невозможно.")
        await edit(c, text, kb([back_btn()]))
    elif section == "name":
        await edit(c, NAME_TEXT, kb_name(u))
    elif section == "rules":
        await edit(c, RULES_TEXT, kb([back_btn()]))
    else:
        await edit(c, MAIN_TEXT, kb_main())
    await c.answer()


@router.callback_query(F.data.startswith("tg:"))
async def cb_toggle(c: CallbackQuery):
    col = {"name": "show_name", "username": "show_username",
           "birth": "show_birth"}.get(c.data.split(":", 1)[1])
    if not col:
        return await c.answer()
    x(f"UPDATE users SET {col}=1-{col} WHERE user_id=?", (c.from_user.id,))
    await edit(c, NAME_TEXT, kb_name(get_user(c.from_user.id)))
    await c.answer()


@router.message(StateFilter(None), F.chat.type == "private")
async def on_post(m: Message):
    if m.text and m.text.startswith("/"):
        return
    uid = m.from_user.id
    if m.media_group_id:
        now = time.time()
        for k in [k for k, t in _seen_groups.items() if now - t > 60]:
            _seen_groups.pop(k, None)
        if m.media_group_id not in _seen_groups:
            _seen_groups[m.media_group_id] = now
            await m.reply(ALBUM_TEXT)
        return
    if m.content_type not in ALLOWED_TYPES:
        return await m.reply(FORBIDDEN_TEXT)
    reason = block_reason(get_user(uid))
    if reason:
        return await m.reply(f"{E_INFO} {esc(reason)}")
    old = PENDING.pop(uid, None)
    if old:
        await safe_delete(uid, old["ready"])
        await safe_delete(uid, old["src"])
    ready = await m.reply(READY_TEXT, reply_markup=kb_publish())
    PENDING[uid] = {"src": m.message_id, "ready": ready.message_id}


@router.callback_query(F.data == "pub")
async def cb_publish(c: CallbackQuery):
    uid = c.from_user.id
    p = PENDING.get(uid)
    if not p or p["ready"] != c.message.message_id:
        return await c.answer("Пост не найден. Отправьте его заново.", show_alert=True)
    u = get_user(uid)
    reason = block_reason(u)
    if reason:
        return await c.answer(f"ℹ️ {reason}", show_alert=True)
    PENDING.pop(uid, None)
    await c.answer("✈️ Публикуем…")
    now = time.time()
    pid = x("INSERT INTO posts(author_id,created,kind) VALUES(?,?, 'post')", (uid, now))
    old_level = level_of(u["posts"])
    next_at = u["next_post_at"] if uid in ADMINS else now + COOLDOWN
    x("UPDATE users SET posts=posts+1, next_post_at=? WHERE user_id=?", (next_at, uid))
    spawn(run_publish(pid, uid, p["src"], p["ready"], old_level))


async def run_publish(pid: int, uid: int, src_msg: int, ready_msg: int, old_level: int):
    try:
        await safe_delete(uid, ready_msg)
        header = await build_header(get_user(uid))
        await broadcast(pid, uid, uid, src_msg, header, with_kb=True)
        await safe_delete(uid, src_msg)
        new_level = level_of(get_user(uid)["posts"])
        if new_level > old_level:
            await notify(uid, f"{E_CROWN} <b>Новый уровень!</b> Теперь ваш уровень: "
                              f"{lvl_tg(new_level)}")
    except Exception:
        log.exception("publish failed")


@router.callback_query(F.data.startswith("r:"))
async def cb_react(c: CallbackQuery):
    _, pid, v = c.data.split(":")
    pid, v = int(pid), int(v)
    post = q1("SELECT * FROM posts WHERE id=?", (pid,))
    if not post or post["deleted"]:
        return await c.answer("Этот пост уже удалён.", show_alert=True)
    uid = c.from_user.id
    cur = q1("SELECT value FROM reactions WHERE post_id=? AND user_id=?", (pid, uid))
    if cur and cur["value"] == v:
        x("DELETE FROM reactions WHERE post_id=? AND user_id=?", (pid, uid))
        await c.answer("Реакция убрана")
    else:
        x("INSERT OR REPLACE INTO reactions(post_id,user_id,value) VALUES(?,?,?)",
          (pid, uid, v))
        await c.answer("👍🏻 Вам нравится" if v == 1 else "👎🏻 Вам не нравится")
    schedule_refresh(pid)


@router.callback_query(F.data.startswith("del:"))
async def cb_delete(c: CallbackQuery):
    pid = int(c.data.split(":")[1])
    post = q1("SELECT * FROM posts WHERE id=?", (pid,))
    if not post or post["deleted"]:
        return await c.answer("Этот пост уже удалён.", show_alert=True)
    if c.from_user.id != post["author_id"] and c.from_user.id not in ADMINS:
        return await c.answer("Нет доступа.", show_alert=True)
    await c.answer("🗑 Удаляю…")
    await delete_post(pid)


@router.callback_query(F.data.startswith("rep:"))
async def cb_report(c: CallbackQuery):
    pid = int(c.data.split(":")[1])
    uid = c.from_user.id
    post = q1("SELECT * FROM posts WHERE id=?", (pid,))
    if not post or post["deleted"]:
        return await c.answer("Этот пост уже удалён.", show_alert=True)
    if post["author_id"] == uid:
        return await c.answer("Вы не можете пожаловаться на свой пост.", show_alert=True)
    if q1("SELECT 1 FROM reports WHERE post_id=? AND reporter_id=?", (pid, uid)):
        return await c.answer("Вы уже отправили жалобу на этот пост.", show_alert=True)
    d = q1("SELECT message_id,header_id FROM deliveries WHERE post_id=? AND user_id=?",
           (pid, uid))
    if not d:
        return await c.answer("Не удалось найти пост.", show_alert=True)
    rid = x("INSERT INTO reports(post_id,reporter_id,culprit_id,created) VALUES(?,?,?,?)",
            (pid, uid, post["author_id"], time.time()))
    await c.answer("⚠️ Жалоба отправлена администраторам.", show_alert=True)
    rep = q1("SELECT * FROM reports WHERE id=?", (rid,))
    for admin in ADMINS:
        try:
            if d["header_id"]:
                await bot.copy_message(admin, uid, d["header_id"])
            copy = await bot.copy_message(admin, uid, d["message_id"])
            msg = await bot.send_message(
                admin, report_text(rep), reply_markup=report_kb(rid),
                reply_parameters=ReplyParameters(message_id=copy.message_id,
                                                 allow_sending_without_reply=True))
            x("INSERT OR REPLACE INTO report_msgs(report_id,admin_id,message_id) "
              "VALUES(?,?,?)", (rid, admin, msg.message_id))
        except TelegramAPIError as e:
            log.warning("report to admin %s failed: %s", admin, e)


# ───────────────────────────── Жалобы: интерфейс админов ─────────────────────────────
def report_text(rep) -> str:
    t = (f"{E_WARN} <b>Жалоба #{rep['id']}</b>\n\n"
         f"<b>От:</b> {ulink(rep['reporter_id'])}\n"
         f"<b>На:</b> {ulink(rep['culprit_id'])}\n"
         f"<b>Пост:</b> №{rep['post_id']}\n\n"
         f"<b>Виновник:</b> {esc(status_of(rep['culprit_id']))}\n"
         f"<b>Жалобщик:</b> {esc(status_of(rep['reporter_id']))}")
    if rep["log"]:
        t += "\n\n" + "\n".join(f"• {esc(line)}" for line in rep["log"].split("\n"))
    return t


def report_kb(rid: int):
    return kb(
        [btn("⏳ Ограничить виновника", f"ar:{rid}:res:c")],
        [btn("🚫 Забанить виновника", f"ar:{rid}:ban:c")],
        [btn("Предупредить виновника", f"ar:{rid}:warn:c", icon="warn")],
        [btn("♻️ Снять наказания с виновника", f"ar:{rid}:clr:c")],
        [btn("⏳ Ограничить жалобщика", f"ar:{rid}:res:r")],
        [btn("🚫 Забанить жалобщика", f"ar:{rid}:ban:r")],
        [btn("Предупредить жалобщика", f"ar:{rid}:warn:r", icon="warn")],
        [btn("♻️ Снять наказания с жалобщика", f"ar:{rid}:clr:r")],
        [btn("Удалить пост", f"adel:{rid}", icon="trash", style="danger")])


DURATIONS = [("10 минут", 600), ("30 минут", 1800), ("1 час", 3600), ("6 часов", 21600),
             ("1 день", 86400), ("7 дней", 604800), ("30 дней", 2592000)]


def duration_rows(prefix: str):
    rows, row = [], []
    for label, secs in DURATIONS:
        row.append(btn(label, f"{prefix}:{secs}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return rows


async def refresh_report(rid: int):
    rep = q1("SELECT * FROM reports WHERE id=?", (rid,))
    if not rep:
        return
    text, markup = report_text(rep), report_kb(rid)
    for r in q("SELECT admin_id,message_id FROM report_msgs WHERE report_id=?", (rid,)):
        try:
            await bot.edit_message_text(text, chat_id=r["admin_id"],
                                        message_id=r["message_id"], reply_markup=markup)
        except TelegramBadRequest:
            pass
        except TelegramAPIError as e:
            log.warning("refresh report: %s", e)


def add_log(rid: int, admin: User, what: str):
    who = f"@{admin.username}" if admin.username else admin.first_name
    rep = q1("SELECT log FROM reports WHERE id=?", (rid,))
    line = f"{who}: {what}"
    new = (rep["log"] + "\n" if rep and rep["log"] else "") + line
    x("UPDATE reports SET log=? WHERE id=?", (new, rid))


@admin_router.callback_query(F.data.startswith("ar:"))
async def cb_report_action(c: CallbackQuery):
    _, rid, act, t = c.data.split(":")
    rid = int(rid)
    rep = q1("SELECT * FROM reports WHERE id=?", (rid,))
    if not rep:
        return await c.answer("Жалоба не найдена.", show_alert=True)
    target = rep["culprit_id"] if t == "c" else rep["reporter_id"]
    who = "culprit" if t == "c" else "reporter"
    if target in ADMINS:
        return await c.answer("Нельзя наказать администратора.", show_alert=True)
    if act == "res":
        rows = duration_rows(f"ard:{rid}:{t}")
        rows.append([back_btn(f"arm:{rid}")])
        try:
            await c.message.edit_reply_markup(reply_markup=kb(*rows))
        except TelegramBadRequest:
            pass
        return await c.answer("Выберите срок ограничения")
    what = await punish(target, "unban" if act == "clr" else act, who=who)
    if act == "clr":
        x("UPDATE users SET next_post_at=0 WHERE user_id=?", (target,))
        what = "снял все наказания"
    add_log(rid, c.from_user, f"{what} ({'виновнику' if t == 'c' else 'жалобщику'})")
    await refresh_report(rid)
    await c.answer("Готово")


@admin_router.callback_query(F.data.startswith("ard:"))
async def cb_report_duration(c: CallbackQuery):
    _, rid, t, secs = c.data.split(":")
    rid, secs = int(rid), int(secs)
    rep = q1("SELECT * FROM reports WHERE id=?", (rid,))
    if not rep:
        return await c.answer("Жалоба не найдена.", show_alert=True)
    target = rep["culprit_id"] if t == "c" else rep["reporter_id"]
    if target in ADMINS:
        return await c.answer("Нельзя наказать администратора.", show_alert=True)
    what = await punish(target, "res", secs)
    add_log(rid, c.from_user, f"{what} ({'виновнику' if t == 'c' else 'жалобщику'})")
    await refresh_report(rid)
    await c.answer("Готово")


@admin_router.callback_query(F.data.startswith("arm:"))
async def cb_report_menu(c: CallbackQuery):
    rid = int(c.data.split(":")[1])
    try:
        await c.message.edit_reply_markup(reply_markup=report_kb(rid))
    except TelegramBadRequest:
        pass
    await c.answer()


@admin_router.callback_query(F.data.startswith("adel:"))
async def cb_report_delete(c: CallbackQuery):
    rid = int(c.data.split(":")[1])
    rep = q1("SELECT * FROM reports WHERE id=?", (rid,))
    if not rep:
        return await c.answer("Жалоба не найдена.", show_alert=True)
    post = q1("SELECT deleted FROM posts WHERE id=?", (rep["post_id"],))
    if not post or post["deleted"]:
        return await c.answer("Пост уже удалён.", show_alert=True)
    await c.answer("🗑 Удаляю пост…")
    await delete_post(rep["post_id"])
    add_log(rid, c.from_user, "удалил пост")
    await refresh_report(rid)


# ───────────────────────────── Админ-панель ─────────────────────────────
class A(StatesGroup):
    bc = State()
    msg_target = State()
    msg_text = State()
    target = State()
    duration = State()
    import_file = State()


ACT_TITLES = {"ban": "🚫 Забанить", "unban": "✅ Разбанить",
              "res": "⏳ Ограничить публикацию", "warn": "⚠️ Предупредить",
              "timer": "⏱ Изменить таймер публикации"}


def panel_text() -> str:
    users = q1("SELECT COUNT(*) n FROM users WHERE started=1")["n"]
    banned = q1("SELECT COUNT(*) n FROM users WHERE ban=1")["n"]
    posts = q1("SELECT COUNT(*) n FROM posts WHERE kind='post'")["n"]
    return (f"{E_SET} <b>Админ-панель Stenka</b>\n\n"
            f"👥 Пользователей: <b>{users}</b>\n"
            f"🚫 В бане: <b>{banned}</b>\n"
            f"📝 Постов опубликовано: <b>{posts}</b>")


def panel_kb():
    return kb([btn("📢 Рассылка", "pn:bc"), btn("✉️ Сообщение", "pn:send")],
              [btn("↩️ Отозвать рассылку", "pn:revoke")],
              [btn("Наказания", "pn:pun", icon="warn")],
              [btn("🗄 Скачать базу", "pn:db"), btn("📥 Импорт базы", "pn:imp")])


def pun_kb():
    return kb([btn(ACT_TITLES["ban"], "pn:act:ban"), btn(ACT_TITLES["unban"], "pn:act:unban")],
              [btn(ACT_TITLES["res"], "pn:act:res")],
              [btn(ACT_TITLES["warn"], "pn:act:warn")],
              [btn(ACT_TITLES["timer"], "pn:act:timer")],
              [back_btn("pn:main")])


async def panel_edit(chat_id: int, mid: int, text: str, markup=None):
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=mid,
                                    reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            await bot.send_message(chat_id, text, reply_markup=markup)


def resolve_target(text: str) -> Optional[int]:
    t = (text or "").strip()
    m = re.search(r"user_id=(\d+)", t)
    if m:
        t = m.group(1)
    if re.fullmatch(r"\d{4,}", t):
        uid = int(t)
        x("INSERT OR IGNORE INTO users(user_id,joined) VALUES(?,?)", (uid, time.time()))
        return uid
    t = t.replace("https://t.me/", "").replace("t.me/", "").lstrip("@")
    if not t:
        return None
    row = q1("SELECT user_id FROM users WHERE lower(username)=lower(?)", (t,))
    return row["user_id"] if row else None


@admin_router.message(Command("panel"))
async def cmd_panel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(panel_text(), reply_markup=panel_kb())


@admin_router.callback_query(F.data.startswith("pn:"))
async def cb_panel(c: CallbackQuery, state: FSMContext):
    parts = c.data.split(":")
    cmd = parts[1]
    mid, chat = c.message.message_id, c.message.chat.id

    if cmd == "main":
        await state.clear()
        await edit(c, panel_text(), panel_kb())
    elif cmd == "pun":
        await state.clear()
        await edit(c, f"{E_WARN} <b>Наказания</b>\n\nВыберите действие:", pun_kb())
    elif cmd == "bc":
        await state.set_state(A.bc)
        await state.update_data(panel=mid)
        await edit(c, "📢 <b>Рассылка</b>\n\nОтправьте сообщение (текст, фото, видео и т.д.) — "
                      "оно придёт всем пользователям бота.", kb([back_btn("pn:main")]))
    elif cmd == "send":
        await state.set_state(A.msg_target)
        await state.update_data(panel=mid)
        await edit(c, "✉️ <b>Сообщение пользователю</b>\n\nОтправьте @username или ID получателя.",
                   kb([back_btn("pn:main")]))
    elif cmd == "revoke":
        await state.clear()
        rows = q("SELECT p.id, p.created, "
                 "(SELECT COUNT(*) FROM deliveries d WHERE d.post_id=p.id) n "
                 "FROM posts p WHERE p.kind='broadcast' AND p.deleted=0 "
                 "ORDER BY p.id DESC LIMIT 10")
        if not rows:
            await edit(c, "↩️ <b>Отзыв рассылки</b>\n\nАктивных рассылок нет.",
                       kb([back_btn("pn:main")]))
        else:
            buttons = [[btn(f"#{r['id']} • {fmt_dt(r['created'])} • {r['n']} шт.",
                            f"pn:rv:{r['id']}")] for r in rows]
            buttons.append([back_btn("pn:main")])
            await edit(c, "↩️ <b>Отзыв рассылки</b>\n\nВыберите рассылку — сообщение "
                          "будет удалено у всех пользователей.", kb(*buttons))
    elif cmd == "rv":
        pid = int(parts[2])
        await c.answer("Отзываю…")
        await edit(c, "⏳ Отзываю рассылку…")
        await delete_post(pid)
        await edit(c, f"{E_OK} Рассылка #{pid} отозвана.", kb([back_btn("pn:revoke")]))
        return
    elif cmd == "db":
        await c.answer("Готовлю файл…")
        data = await asyncio.to_thread(export_db)
        name = datetime.now(TZ).strftime("stenka_db_%Y%m%d_%H%M.txt")
        await bot.send_document(chat, BufferedInputFile(data.encode("utf-8"), name),
                                caption="🗄 База данных Stenka (без текстов и медиа постов).")
        return
    elif cmd == "imp":
        await state.set_state(A.import_file)
        await state.update_data(panel=mid)
        await edit(c, "📥 <b>Импорт базы</b>\n\nОтправьте .txt файл, полученный через "
                      "«Скачать базу». Записи с одинаковыми ключами будут перезаписаны, "
                      "остальные сохранятся.", kb([back_btn("pn:main")]))
    elif cmd == "act":
        act = parts[2]
        await state.set_state(A.target)
        await state.update_data(panel=mid, act=act)
        await edit(c, f"<b>{ACT_TITLES[act]}</b>\n\nОтправьте @username или ID пользователя.",
                   kb([back_btn("pn:pun")]))
    elif cmd == "dur":
        data = await state.get_data()
        if await state.get_state() != A.duration.state or "tgt" not in data:
            return await c.answer("Сессия устарела.", show_alert=True)
        await finish_duration(chat, data, int(parts[2]), state)
    await c.answer()


async def finish_duration(chat: int, data: dict, secs: int, state: FSMContext):
    act, tgt = data["act"], data["tgt"]
    what = await punish(tgt, act, secs)
    await state.clear()
    await panel_edit(chat, data["panel"],
                     f"{E_OK} {ulink(tgt)}: {esc(what)}.", kb([back_btn("pn:pun")]))


@admin_router.message(A.bc)
async def st_broadcast(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    pid = x("INSERT INTO posts(author_id,created,kind) VALUES(?,?, 'broadcast')",
            (m.from_user.id, time.time()))
    await panel_edit(m.chat.id, data["panel"], "⏳ Рассылка идёт…")

    async def job():
        try:
            ok, fail = await broadcast(pid, m.from_user.id, m.chat.id, m.message_id, None, False)
            await panel_edit(m.chat.id, data["panel"],
                             f"{E_OK} Рассылка #{pid} завершена.\n\nДоставлено: <b>{ok}</b>\n"
                             f"Не доставлено: <b>{fail}</b>", kb([back_btn("pn:main")]))
        except Exception:
            log.exception("broadcast failed")

    spawn(job())


@admin_router.message(A.msg_target)
async def st_msg_target(m: Message, state: FSMContext):
    data = await state.get_data()
    uid = resolve_target(m.text or "")
    if uid is None:
        return await panel_edit(m.chat.id, data["panel"],
                                "❌ Пользователь не найден. Отправьте @username или ID ещё раз.",
                                kb([back_btn("pn:main")]))
    await state.set_state(A.msg_text)
    await state.update_data(tgt=uid)
    await panel_edit(m.chat.id, data["panel"],
                     f"✉️ Получатель: {ulink(uid)}\n\nТеперь отправьте сообщение.",
                     kb([back_btn("pn:main")]))


@admin_router.message(A.msg_text)
async def st_msg_text(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    try:
        await bot.copy_message(data["tgt"], m.chat.id, m.message_id)
        text = f"{E_OK} Сообщение отправлено: {ulink(data['tgt'])}"
    except TelegramAPIError as e:
        text = f"❌ Не удалось отправить: {esc(str(e))}"
    await panel_edit(m.chat.id, data["panel"], text, kb([back_btn("pn:main")]))


@admin_router.message(A.target)
async def st_target(m: Message, state: FSMContext):
    data = await state.get_data()
    uid = resolve_target(m.text or "")
    if uid is None:
        return await panel_edit(m.chat.id, data["panel"],
                                "❌ Пользователь не найден. Отправьте @username или ID ещё раз.",
                                kb([back_btn("pn:pun")]))
    if uid in ADMINS:
        return await panel_edit(m.chat.id, data["panel"],
                                "❌ Нельзя наказать администратора.", kb([back_btn("pn:pun")]))
    act = data["act"]
    if act in ("res", "timer"):
        await state.set_state(A.duration)
        await state.update_data(tgt=uid)
        rows = duration_rows("pn:dur")
        rows.append([btn("♻️ Сбросить", "pn:dur:0")])
        rows.append([back_btn("pn:pun")])
        hint = ("Выберите срок или отправьте свой, например <code>90m</code>, <code>2h</code>, "
                "<code>3d</code>.")
        if act == "timer":
            hint += "\nЕсли у пользователя уже стоит таймер — он продлится."
        return await panel_edit(m.chat.id, data["panel"],
                                f"<b>{ACT_TITLES[act]}</b>\n{ulink(uid)}\n\n{hint}", kb(*rows))
    what = await punish(uid, act)
    await state.clear()
    await panel_edit(m.chat.id, data["panel"], f"{E_OK} {ulink(uid)}: {esc(what)}.",
                     kb([back_btn("pn:pun")]))


@admin_router.message(A.duration)
async def st_duration(m: Message, state: FSMContext):
    data = await state.get_data()
    secs = parse_duration(m.text or "")
    if secs is None:
        return await panel_edit(
            m.chat.id, data["panel"],
            "❌ Не понял срок. Примеры: <code>30m</code>, <code>2h</code>, <code>3d</code>, "
            "<code>1w</code>.", kb([back_btn("pn:pun")]))
    await finish_duration(m.chat.id, data, secs, state)


@admin_router.message(A.import_file)
async def st_import(m: Message, state: FSMContext):
    data = await state.get_data()
    if not m.document:
        return await panel_edit(m.chat.id, data["panel"],
                                "❌ Нужен файл .txt. Отправьте его ещё раз.",
                                kb([back_btn("pn:main")]))
    try:
        buf = io.BytesIO()
        await bot.download(m.document, destination=buf)
        parsed = json.loads(buf.getvalue().decode("utf-8"))
        counts = await asyncio.to_thread(import_db, parsed)
    except Exception as e:
        log.exception("import failed")
        return await panel_edit(m.chat.id, data["panel"],
                                f"❌ Не удалось импортировать: {esc(str(e))}",
                                kb([back_btn("pn:main")]))
    await state.clear()
    lines = "\n".join(f"• {t}: {n}" for t, n in counts.items())
    await panel_edit(m.chat.id, data["panel"], f"{E_OK} База импортирована.\n\n{lines}",
                     kb([back_btn("pn:main")]))


# ───────────────────────────── Служебное ─────────────────────────────
async def cleanup_loop():
    while True:
        try:
            border = time.time() - POST_TTL_DAYS * 86400
            old = [r["id"] for r in q("SELECT id FROM posts WHERE created<?", (border,))]
            for pid in old:
                x("DELETE FROM deliveries WHERE post_id=?", (pid,))
                x("DELETE FROM reactions WHERE post_id=?", (pid,))
                x("UPDATE posts SET deleted=1 WHERE id=?", (pid,))
        except Exception:
            log.exception("cleanup failed")
        await asyncio.sleep(6 * 3600)


async def main():
    dp = Dispatcher(storage=MemoryStorage())
    guard = Guard()
    dp.message.outer_middleware(guard)
    dp.callback_query.outer_middleware(guard)
    dp.include_router(admin_router)
    dp.include_router(router)
    spawn(cleanup_loop())
    await bot.delete_webhook(drop_pending_updates=False)
    me = await bot.get_me()
    log.info("Stenka запущен как @%s", me.username)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
