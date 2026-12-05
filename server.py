# -*- coding: utf-8 -*-
"""
Stenka — бот-«стенка» с постами, уровнями, админ-панелью, Великой бойней и викториной.

Запуск:
    pip install "aiogram>=3.13"
    export BOT_TOKEN=123:ABC        # токен бота (переменная хоста BOT_TOKEN)
    python bot.py

Необязательные переменные: DB_PATH (по умолчанию stenka.db), BTN_ICONS=0 (отключить премиум-иконки в кнопках).
Премиум-эмодзи в тексте и кнопках работают, если у владельца бота есть Telegram Premium.
В базе хранятся только настройки, уровни, наказания и события. Тексты и медиа постов НЕ сохраняются.
"""
import asyncio
import html
import io
import json
import logging
import os
import random
import sqlite3
import time
from datetime import datetime

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramRetryAfter)
from aiogram.filters import Command, CommandStart
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, LinkPreviewOptions, Message,
                           ReplyParameters)

# ───────────────────────────── конфиг ─────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("API_TOKEN")
if not BOT_TOKEN:
    raise SystemExit("Не задана переменная окружения BOT_TOKEN (добавьте её в настройках бота на хосте)")
ADMINS = {6977407005, 5068550043}
DB_PATH = os.getenv("DB_PATH", "stenka.db")
BTN_ICONS = os.getenv("BTN_ICONS", "1") == "1"
POST_MAX = 250
NICK_MAX = 16
LEVELS = [0, 10, 30, 70, 150, 300, 500, 800, 1200, 2000]
POST_TTL = 3 * 86400  # сколько хранить связи «пост → сообщения у пользователей»
NL = "\n"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("stenka")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
r = Router()
NOPREV = LinkPreviewOptions(is_disabled=True)

# ───────────────────────────── премиум-эмодзи ─────────────────────────────
E = {
    "sword": ("5454014806950429357", "⚔️"), "info": ("6028435952299413210", "ℹ️"),
    "back": ("5362072935966195148", "◀️"), "trash": ("6039522349517115015", "🗑"),
    "l1": ("5794164805065514131", "1⃣"), "l2": ("5794085322400733645", "2⃣"),
    "l3": ("5794280000383358988", "3⃣"), "l4": ("5794241397217304511", "4⃣"),
    "l5": ("5793985348446984682", "5⃣"), "l6": ("5794324702402976226", "6⃣"),
    "l7": ("5793942849745591465", "7⃣"), "l8": ("5793926687783655907", "8⃣"),
    "l9": ("5793979472931723221", "9️⃣"), "l10": ("5794375786743995258", "🔟"),
    "gear": ("5904258298764334001", "⚙️"), "plane": ("6028346797368283073", "✈️"),
    "warn": ("5355133243773435190", "⚠️"), "brick": ("5233558825751064616", "🧱"),
    "tiger": ("6030474781864759622", "🐅"), "frog": ("5882207227997066107", "🐸"),
    "pic": ("5890840627658102916", "🖼️"), "eye": ("5935757052042285202", "👁️"),
    "dragon": ("5890974664997477030", "🐉"), "check": ("5938252440926163756", "✅"),
    "rhino": ("5870998024779468554", "🦏"), "ballot": ("5985596818912712352", "☑️"),
    "cross": ("5985346521103604145", "❌"), "user": ("5904630315946611415", "👤"),
    "cal": ("5890937706803894250", "🗓️"), "crown": ("5805553606635559688", "👑"),
    "up": ("6041720006973067267", "👍🏻"), "down": ("6041716699848249286", "👎🏻"),
    # бойня
    "circle": ("5465465194056525619", "⭕"), "gun": ("5454177848203951217", "🔫"),
    "grave": ("5463186335948878489", "🪦"), "clover": ("5453870826761765894", "☘️"),
    "b_rev": ("5453958478454341679", "✨"), "b_bomb": ("5226813248900187912", "💣"),
    "b_bless": ("5226893221191237996", "🙏"), "b_armor": ("5454168390685965478", "🛡"),
    "kill": ("5463274047771000031", "🏆"), "night": ("5226662903569989373", "🌙"),
    "double": ("5256047523620995497", "✨"), "boss": ("5228962845672096235", "👹"),
    "allbuff": ("5226928895189598791", "🎁"), "exec": ("5375312095346704820", "💀"),
    "win": ("5463071033256848094", "🏆"),
    # викторина
    "quiz": ("5442772214657090246", "❓"), "dash": ("5253714716429151085", "➖"),
    "timer": ("5445301658336652166", "⏱"), "pts": ("5443095161838008266", "🏅"),
    "q1": ("5440788313428486222", "1️⃣"), "q2": ("5440694863530061361", "2️⃣"),
    "q3": ("5440786062865626171", "3️⃣"), "q4": ("5440598334140083637", "4️⃣"),
    "q5": ("5440668483840929879", "5️⃣"), "q6": ("5440430306429530298", "6️⃣"),
    "q7": ("5440611356480926409", "7️⃣"), "q8": ("5440437766787721521", "8️⃣"),
    "q9": ("5440367741640928800", "9️⃣"),
}


def ce(name):
    i, f = E[name]
    return f'<tg-emoji emoji-id="{i}">{f}</tg-emoji>'


def btn(text, data, icon=None, style=None):
    kw = {}
    if icon:
        if BTN_ICONS:
            kw["icon_custom_emoji_id"] = E[icon][0]
        else:
            text = E[icon][1] + " " + text
    if style:  # primary (синяя) / success (зелёная) / danger (красная)
        kw["style"] = style
    return InlineKeyboardButton(text=text, callback_data=data, **kw)


def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(x) for x in rows])


def back_row(to):
    return [btn("Назад", to, "back")]


# ───────────────────────────── база данных ─────────────────────────────
con = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False)
con.row_factory = sqlite3.Row
con.execute("PRAGMA journal_mode=WAL")
con.executescript("""
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, username TEXT, full_name TEXT, nick TEXT, nick_l TEXT,
 show_name INTEGER DEFAULT 0, show_user INTEGER DEFAULT 0, show_bd INTEGER DEFAULT 0,
 posts INTEGER DEFAULT 0, posts_orig INTEGER DEFAULT 0,
 timer_until REAL DEFAULT 0, restricted_until REAL DEFAULT 0,
 banned INTEGER DEFAULT 0, warns INTEGER DEFAULT 0, active INTEGER DEFAULT 1, joined REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS posts(id INTEGER PRIMARY KEY AUTOINCREMENT, author INTEGER, ts REAL, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS deliveries(post_id INTEGER, user_id INTEGER, msg_id INTEGER, extra_id INTEGER, PRIMARY KEY(post_id,user_id));
CREATE TABLE IF NOT EXISTS reactions(post_id INTEGER, user_id INTEGER, val INTEGER, PRIMARY KEY(post_id,user_id));
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER, reporter INTEGER, culprit INTEGER, ts REAL, log TEXT DEFAULT '', UNIQUE(post_id,reporter));
CREATE TABLE IF NOT EXISTS report_msgs(report_id INTEGER, admin_id INTEGER, msg_id INTEGER);
CREATE TABLE IF NOT EXISTS broadcasts(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, admin INTEGER, cnt INTEGER);
CREATE TABLE IF NOT EXISTS bc_msgs(bc_id INTEGER, user_id INTEGER, msg_id INTEGER);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, status TEXT, cfg TEXT, created REAL);
CREATE TABLE IF NOT EXISTS ev_players(event_id INTEGER, user_id INTEGER, confirmed INTEGER DEFAULT 0, PRIMARY KEY(event_id,user_id));
CREATE TABLE IF NOT EXISTS ev_msgs(event_id INTEGER, user_id INTEGER, msg_id INTEGER);
CREATE INDEX IF NOT EXISTS i_evm ON ev_msgs(event_id);
CREATE INDEX IF NOT EXISTS i_bcm ON bc_msgs(bc_id);
""")


def q(sql, *a):
    return con.execute(sql, a)


def one(sql, *a):
    return con.execute(sql, a).fetchone()


def allr(sql, *a):
    return con.execute(sql, a).fetchall()


def kget(k, d=None):
    x = one("SELECT value FROM kv WHERE key=?", k)
    return x[0] if x else d


def kset(k, v):
    q("INSERT OR REPLACE INTO kv VALUES(?,?)", k, str(v))


def U(uid):
    return one("SELECT * FROM users WHERE id=?", uid)


def touch(u):
    q("INSERT INTO users(id,username,full_name,joined) VALUES(?,?,?,?) "
      "ON CONFLICT(id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name, active=1",
      u.id, u.username, u.full_name, time.time())


# ───────────────────────────── утилиты ─────────────────────────────
def h(s):
    return html.escape(str(s if s is not None else ""), quote=False)


def pl(n, a, b, c):
    n = abs(int(n))
    if 11 <= n % 100 <= 14:
        return c
    return a if n % 10 == 1 else b if 2 <= n % 10 <= 4 else c


def fmt_t(s):
    s = max(0, int(s))
    hh, rem = divmod(s, 3600)
    mm, ss = divmod(rem, 60)
    return f"{hh:02d}:{mm:02d}:{ss:02d}" if hh else f"{mm:02d}:{ss:02d}"


def fmt_dur(s):
    s = int(s)
    if s >= 86400 and s % 86400 == 0:
        return f"{s // 86400} дн."
    if s >= 3600 and s % 3600 == 0:
        return f"{s // 3600} ч."
    if s >= 60 and s % 60 == 0:
        return f"{s // 60} мин."
    return f"{s} сек."


def level_of(posts):
    return sum(1 for t in LEVELS if posts >= t)


def uname(row):
    if row is None:
        return "—"
    return "@" + row["username"] if row["username"] else h(row["full_name"] or row["id"])


def ulink(uid):
    row = U(uid)
    link = f"tg://openmessage?user_id={uid}"
    return f'{uname(row)} (<a href="{link}">{link}</a>)'


def posts_paused():
    return kget("paused", "0") == "1" or EV_PAUSE


def cooldown():
    return int(kget("cooldown", 300))


def qnum(i):
    return ce(f"q{i}") if i <= 9 else ce("l10")


# ───────────────────────────── отправка с лимитами ─────────────────────────────
class Limiter:
    def __init__(self, rate):
        self.interval = 1.0 / rate
        self.next = 0.0
        self.lock = asyncio.Lock()

    async def wait(self):
        async with self.lock:
            now = time.monotonic()
            t = max(now, self.next)
            self.next = t + self.interval
        if t > now:
            await asyncio.sleep(t - now)


LIM = Limiter(27)


async def safe(fn, *a, _uid=None, **kw):
    for _ in range(4):
        await LIM.wait()
        try:
            return await fn(*a, **kw)
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            if _uid:
                q("UPDATE users SET active=0 WHERE id=?", _uid)
            return None
        except TelegramBadRequest as e:
            s = str(e)
            if "not modified" not in s and "not found" not in s:
                log.warning("BadRequest %s: %s", getattr(fn, "__name__", fn), s[:300])
            return None
        except TelegramAPIError as e:
            log.warning("API error: %s", e)
            return None
        except Exception as e:  # сеть и прочее
            log.warning("Error: %s", e)
            await asyncio.sleep(1)
    return None


async def send(uid, text, markup=None, **kw):
    return await safe(bot.send_message, uid, text, reply_markup=markup,
                      link_preview_options=NOPREV, _uid=uid, **kw)


async def notify_admins(text, markup=None):
    for a in ADMINS:
        await send(a, text, markup)


# ───────────────────────────── состояния в памяти ─────────────────────────────
PENDING = {}    # uid -> черновик поста (в БД не пишется)
STATUS = {}     # uid -> id служебного сообщения
NICKWAIT = {}   # uid -> (chat, msg_id) меню ника
ASTATE = {}     # admin -> состояние ввода
PANEL = {}      # admin -> (chat, msg_id) сообщение панели
REFRESH = {}    # post_id -> нужно ли ещё одно обновление
WIN = {}        # uid -> (event_id, until)
CUR = None      # текущее идущее событие (бойня/викторина)
EV_PAUSE = False
ANN_COUNT = {}


async def say(uid, text, markup=None):
    """Служебное сообщение пользователю: прошлое служебное удаляется (не дублируем)."""
    old = STATUS.pop(uid, None)
    if old:
        p = PENDING.get(uid)
        if p and p.get("ready") == old:
            PENDING.pop(uid, None)
        await safe(bot.delete_message, uid, old)
    m = await send(uid, text, markup)
    if m:
        STATUS[uid] = m.message_id
    return m


def in_battle(uid):
    c = CUR
    return bool(c and c["type"] == "battle" and c["players"].get(uid, {}).get("alive"))


# ───────────────────────────── тексты и меню ─────────────────────────────
def main_text():
    return (f"{ce('brick')} <b>Главное меню Stenka</b>\n\n"
            f"{ce('tiger')} Здесь вы можете публиковать любые посты которые не противоречат правилам, "
            f"общаться и делать что угодно.\n\n"
            f"{ce('frog')} После создания поста он появляется у всех в личных сообщениях")


def main_kb():
    return kb([btn("Уровень", "m:lvl", "crown")], [btn("Имя", "m:name", "rhino")],
              [btn("Правила", "m:rules", "warn")])


def rules_text():
    return (f"{ce('warn')} <b>Правила использования бота</b>\n\n"
            f"{ce('pic')} Разрешены такие медиа как: текст, фото, видео, музыка, голосовые сообщения, gif, кружки "
            f"и несколько других. Запрещены файлы, опросы и геопозиции.\n\n"
            f"{ce('eye')} Запрещено 18+ в любом виде, оголённые участки кожи в интимных местах и прочее.\n\n"
            f"{ce('dragon')} Запрещено неадекватное поведение, оскорбления, религия, политика, ЛГБТ пропаганда. "
            f"Нельзя публиковать личные данные и тому подобное. За нарушения предусмотрен вечный или временный бан.\n\n"
            f"{ce('check')} Разрешено присылать безопасные реферальные ссылки без обязательств что-то оплачивать и прочее. "
            f"Возможен пиар личных каналов без продаж, платных подписок и прочих платных услуг. "
            f"Юзернеймы в постах указывать можно.")


def lvl_text(posts):
    lv = level_of(posts)
    if lv < 10:
        need = LEVELS[lv] - posts
        nxt = f"До следующего уровня {need} {pl(need, 'пост', 'поста', 'постов')}"
    else:
        nxt = "Вы достигли максимального уровня"
    return (f"{ce('crown')} <b>Мой уровень</b>\n\nТекущий уровень: {ce('l' + str(lv))}\n{nxt}\n\n"
            f"{ce('info')} Уровень поднимается за счёт количества выложенных постов. "
            f"Сбросить его или повысить другими способами невозможно.")


def name_text():
    return (f"{ce('rhino')} Ваше имя в постах берется из вашего телеграм профиля, также вы можете разрешить показать "
            f"ваш юзернейм или дату рождения (если есть). По умолчанию все выключено.")


def name_kb(row):
    def sw(on):
        return "ballot" if on else "cross"
    return kb([btn("👤 Имя", "t:name", sw(row["show_name"]))],
              [btn("🦏 Юзернейм", "t:user", sw(row["show_user"]))],
              [btn("🗓️ Дата рождения", "t:bd", sw(row["show_bd"]))],
              [btn("Игровой ник", "m:nick", "sword")],
              back_row("m:main"))


def nick_text(row, note=None):
    cur = h(row["nick"]) if row["nick"] else "не задан"
    t = (f"{ce('sword')} <b>Игровой ник</b>\n\nТекущий ник: <b>{cur}</b>\n\n"
         f"{ce('info')} Ник будет использоваться для великих сражений (и викторин). "
         f"Отправьте новый ник сообщением — до {NICK_MAX} символов. Его можно менять в любой момент.")
    if note:
        t += f"\n\n{note}"
    return t


def nick_kb(row):
    rows = []
    if row["nick"]:
        rows.append([btn("Удалить ник", "m:nickdel", "trash")])
    rows.append(back_row("m:name"))
    return kb(*rows)


async def show(cb, text, markup):
    try:
        await cb.message.edit_text(text, reply_markup=markup, link_preview_options=NOPREV)
    except TelegramBadRequest as e:
        if "not modified" in str(e):
            return
        await send(cb.message.chat.id, text, markup)


def exit_kb():
    return kb([btn("Выйти из бойни", "bt:exit", "cross", "danger")])


def battle_notice():
    return (f"{ce('sword')} Вы участвуете в Великой бойне. Публикация постов и меню сейчас недоступны. "
            f"Чтобы выйти из бойни, нажмите кнопку ниже.")


# ───────────────────────────── middleware ─────────────────────────────
class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = event.from_user
        if not u or u.is_bot:
            return
        is_cb = isinstance(event, CallbackQuery)
        chat = event.message.chat if is_cb else event.chat
        if not chat or chat.type != "private":
            if is_cb:
                await event.answer()
            return
        touch(u)
        row = U(u.id)
        adm = u.id in ADMINS
        if row["banned"] and not adm:
            if is_cb:
                await event.answer("⛔ Вы заблокированы в боте", show_alert=True)
            else:
                await send(u.id, f"{ce('cross')} Вы заблокированы в боте.")
            return
        if in_battle(u.id):
            d = (event.data or "") if is_cb else ""
            allowed = d.split(":")[0] in ("bt", "ev", "qz")
            if adm:
                if is_cb:
                    allowed = allowed or d.startswith("a:")
                else:
                    allowed = allowed or (event.text or "").startswith("/panel") or u.id in ASTATE
            if not allowed:
                if is_cb:
                    await event.answer("Вы в бойне", show_alert=False)
                await say(u.id, battle_notice(), exit_kb())
                return
        return await handler(event, data)


dp.message.outer_middleware(Gate())
dp.callback_query.outer_middleware(Gate())

# ───────────────────────────── меню пользователя ─────────────────────────────


@r.message(CommandStart())
async def cmd_start(m: Message):
    NICKWAIT.pop(m.from_user.id, None)
    await safe(m.answer, main_text(), reply_markup=main_kb(), _uid=m.from_user.id)  # /start-сообщение никогда не удаляется


@r.callback_query(F.data.startswith("m:"))
async def menu(cb: CallbackQuery):
    uid = cb.from_user.id
    act = cb.data[2:]
    if act != "nick":
        NICKWAIT.pop(uid, None)
    row = U(uid)
    await cb.answer()
    if act == "main":
        await show(cb, main_text(), main_kb())
    elif act == "lvl":
        await show(cb, lvl_text(row["posts"]), kb(back_row("m:main")))
    elif act == "rules":
        await show(cb, rules_text(), kb(back_row("m:main")))
    elif act == "name":
        await show(cb, name_text(), name_kb(row))
    elif act == "nick":
        NICKWAIT[uid] = (cb.message.chat.id, cb.message.message_id)
        await show(cb, nick_text(row), nick_kb(row))
    elif act == "nickdel":
        q("UPDATE users SET nick=NULL, nick_l=NULL WHERE id=?", uid)
        row = U(uid)
        NICKWAIT[uid] = (cb.message.chat.id, cb.message.message_id)
        await show(cb, nick_text(row, f"{ce('check')} Ник удалён."), nick_kb(row))


async def get_birthdate(uid):
    try:
        ch = await bot.get_chat(uid)
        b = getattr(ch, "birthdate", None)
        if b:
            s = f"{b.day:02d}.{b.month:02d}"
            return s + (f".{b.year}" if getattr(b, "year", None) else "")
    except Exception:
        pass
    return None


@r.callback_query(F.data.startswith("t:"))
async def toggles(cb: CallbackQuery):
    uid = cb.from_user.id
    col = {"name": "show_name", "user": "show_user", "bd": "show_bd"}[cb.data[2:]]
    row = U(uid)
    new = 0 if row[col] else 1
    if new and col == "show_user" and not cb.from_user.username:
        await cb.answer("В вашем профиле Telegram нет юзернейма", show_alert=True)
        return
    if new and col == "show_bd" and not await get_birthdate(uid):
        await cb.answer("В вашем профиле Telegram нет даты рождения (или она скрыта от бота)", show_alert=True)
        return
    q(f"UPDATE users SET {col}=? WHERE id=?", new, uid)
    await cb.answer()
    await show(cb, name_text(), name_kb(U(uid)))


async def nick_input(m: Message):
    uid = m.from_user.id
    chat, mid = NICKWAIT[uid]
    t = (m.text or "").strip()
    err = None
    if not m.text:
        err = "Отправьте ник текстом."
    elif not (1 <= len(t) <= NICK_MAX):
        err = f"Ник должен быть от 1 до {NICK_MAX} символов (сейчас {len(t)})."
    elif "\n" in t or t.startswith("/"):
        err = "Ник должен быть в одну строку и не начинаться с «/»."
    elif one("SELECT 1 FROM users WHERE nick_l=? AND id!=?", t.casefold(), uid):
        err = "Этот ник уже занят, придумайте другой."
    await safe(m.delete)
    row = U(uid)
    if err:
        note = f"{ce('warn')} {err}"
    else:
        q("UPDATE users SET nick=?, nick_l=? WHERE id=?", t, t.casefold(), uid)
        row = U(uid)
        note = f"{ce('check')} Ник сохранён."
    try:
        await bot.edit_message_text(nick_text(row, note), chat_id=chat, message_id=mid,
                                    reply_markup=nick_kb(row), link_preview_options=NOPREV)
    except TelegramBadRequest:
        pass


# ───────────────────────────── публикация постов ─────────────────────────────
ALLOWED = {"text", "photo", "video", "audio", "voice", "animation", "video_note", "sticker"}
FORBIDDEN_TEXT = (f"{ce('warn')} Пост содержит запрещённый для публикации материал "
                  f"(Например файл или геопозиция). Попробуйте отправить что-то другое.")


def post_block(uid):
    if posts_paused():
        return f"{ce('info')} Публикация постов временно приостановлена администрацией."
    row = U(uid)
    now = time.time()
    if row["restricted_until"] > now:
        return (f"{ce('info')} Вы ограничены в публикации постов. "
                f"Осталось: {fmt_t(row['restricted_until'] - now)}")
    if row["timer_until"] > now:
        return f"{ce('info')} До следующей публикации поста осталось {fmt_t(row['timer_until'] - now)}"
    return None


async def post_input(m: Message):
    uid = m.from_user.id
    blk = post_block(uid)
    if blk:
        await say(uid, blk)
        return
    ct = m.content_type.value if hasattr(m.content_type, "value") else str(m.content_type)
    if ct not in ALLOWED:
        await say(uid, FORBIDDEN_TEXT)
        return
    if m.media_group_id:
        await say(uid, f"{ce('warn')} Альбомы не поддерживаются — отправьте одно медиа за раз.")
        return
    text = (m.text if ct == "text" else m.caption) or ""
    if len(text) > POST_MAX:
        await say(uid, f"{ce('warn')} Пост слишком длинный: максимум {POST_MAX} символов (сейчас {len(text)}).")
        return
    fid = None
    if ct == "photo":
        fid = m.photo[-1].file_id
    elif ct != "text":
        fid = getattr(m, ct).file_id
    cd = fmt_dur(cooldown())
    msg = (f"{ce('check')} Пост готов к публикации. Нажмите кнопку снизу чтобы отправить его в стенку.\n\n"
           f"{ce('warn')} Пост не сохраняется в базу данных ради безопасности пользователей. "
           f"После публикации вы сможете удалить свой пост. Публиковать можно раз в {cd}")
    s = await say(uid, msg, kb([btn("Опубликовать", "p:pub", "plane", "primary")]))
    if s:
        PENDING[uid] = {"type": ct, "fid": fid, "text": text, "src": m.message_id, "ready": s.message_id}


@r.callback_query(F.data == "p:pub")
async def publish(cb: CallbackQuery):
    uid = cb.from_user.id
    p = PENDING.get(uid)
    if not p or p.get("ready") != cb.message.message_id:
        await cb.answer("Пост устарел, отправьте его заново", show_alert=True)
        await safe(cb.message.delete)
        return
    blk = post_block(uid)
    if blk:
        await cb.answer()
        await say(uid, blk)
        return
    PENDING.pop(uid, None)
    STATUS.pop(uid, None)
    await cb.answer("Публикуем…")
    await safe(bot.delete_message, uid, p["ready"])
    await safe(bot.delete_message, uid, p["src"])
    await publish_post(uid, p)


async def build_info(row):
    lines = []
    if row["show_name"]:
        lines.append(f"{ce('user')} {h(row['full_name'])}")
    if row["show_user"] and row["username"]:
        lines.append(f"{ce('rhino')} @{h(row['username'])}")
    if row["show_bd"]:
        bd = await get_birthdate(row["id"])
        if bd:
            lines.append(f"{ce('cal')} {bd}")
    return NL.join(lines)


def post_kb(pid, likes, dis, can_del, can_rep):
    rows = [[btn(str(likes), f"pr:{pid}:1", "up"), btn(str(dis), f"pr:{pid}:-1", "down")]]
    if can_rep:
        rows.append([btn("Пожаловаться", f"pw:{pid}", "warn", "primary")])
    if can_del:
        rows.append([btn("Удалить", f"pd:{pid}", "trash", "danger")])
    return kb(*rows)


def counts(pid):
    a = one("SELECT COALESCE(SUM(val=1),0) l, COALESCE(SUM(val=-1),0) d FROM reactions WHERE post_id=?", pid)
    return int(a["l"]), int(a["d"])


async def publish_post(uid, p):
    row = U(uid)
    now = time.time()
    old_lv = level_of(row["posts"])
    pid = q("INSERT INTO posts(author,ts) VALUES(?,?)", uid, now).lastrowid
    q("UPDATE users SET posts=posts+1, posts_orig=posts_orig+1, timer_until=? WHERE id=?",
      now + cooldown(), uid)
    info = await build_info(row)
    new_lv = level_of(row["posts"] + 1)
    if new_lv > old_lv:
        await send(uid, f"{ce('crown')} Новый уровень! Теперь ваш уровень: {ce('l' + str(new_lv))}")
    asyncio.create_task(broadcast_post(pid, uid, p, info))


SENDERS = {"photo": ("send_photo", "photo"), "video": ("send_video", "video"),
           "audio": ("send_audio", "audio"), "voice": ("send_voice", "voice"),
           "animation": ("send_animation", "animation"),
           "video_note": ("send_video_note", "video_note"), "sticker": ("send_sticker", "sticker")}


async def send_post_one(uid, pid, author, p, info):
    markup = post_kb(pid, 0, 0, uid == author or uid in ADMINS, uid != author)
    ct = p["type"]
    body = h(p["text"])
    if info:
        body = (body + NL * 2 + info) if body else info
    extra = None
    if ct == "text":
        m = await send(uid, body, markup)
    else:
        name, key = SENDERS[ct]
        kw = {key: p["fid"], "reply_markup": markup}
        if ct not in ("video_note", "sticker"):
            kw["caption"] = body or None
        m = await safe(getattr(bot, name), uid, _uid=uid, **kw)
        if m and ct in ("video_note", "sticker") and info:
            e = await send(uid, info)
            extra = e.message_id if e else None
    if m:
        q("INSERT OR REPLACE INTO deliveries VALUES(?,?,?,?)", pid, uid, m.message_id, extra)


async def broadcast_post(pid, author, p, info):
    ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0")]
    ids = [u for u in ids if not in_battle(u)]
    if author not in ids:
        ids.append(author)
    for i in range(0, len(ids), 30):
        await asyncio.gather(*[send_post_one(u, pid, author, p, info) for u in ids[i:i + 30]],
                             return_exceptions=True)


async def delete_post(pid):
    rows = allr("SELECT user_id,msg_id,extra_id FROM deliveries WHERE post_id=?", pid)
    q("UPDATE posts SET deleted=1 WHERE id=?", pid)
    q("DELETE FROM deliveries WHERE post_id=?", pid)
    q("DELETE FROM reactions WHERE post_id=?", pid)
    jobs = []
    for x in rows:
        jobs.append(safe(bot.delete_message, x["user_id"], x["msg_id"]))
        if x["extra_id"]:
            jobs.append(safe(bot.delete_message, x["user_id"], x["extra_id"]))
    await asyncio.gather(*jobs, return_exceptions=True)


async def refresh_post(pid):
    post = one("SELECT author FROM posts WHERE id=?", pid)
    if not post:
        return
    likes, dis = counts(pid)
    jobs = []
    for x in allr("SELECT user_id,msg_id FROM deliveries WHERE post_id=?", pid):
        u = x["user_id"]
        markup = post_kb(pid, likes, dis, u == post["author"] or u in ADMINS, u != post["author"])
        jobs.append(safe(bot.edit_message_reply_markup, chat_id=u, message_id=x["msg_id"],
                         reply_markup=markup, _uid=u))
    await asyncio.gather(*jobs, return_exceptions=True)


async def refresh_loop(pid):
    try:
        while True:
            REFRESH[pid] = False
            await refresh_post(pid)
            if not REFRESH.get(pid):
                break
    finally:
        REFRESH.pop(pid, None)


def schedule_refresh(pid):
    if pid in REFRESH:
        REFRESH[pid] = True
        return
    REFRESH[pid] = False
    asyncio.create_task(refresh_loop(pid))


@r.callback_query(F.data.startswith("pr:"))
async def react(cb: CallbackQuery):
    _, pid, val = cb.data.split(":")
    pid, val, uid = int(pid), int(val), cb.from_user.id
    post = one("SELECT * FROM posts WHERE id=?", pid)
    if not post or post["deleted"] or not one("SELECT 1 FROM deliveries WHERE post_id=? AND user_id=?", pid, uid):
        await cb.answer("Пост больше недоступен", show_alert=True)
        return
    cur = one("SELECT val FROM reactions WHERE post_id=? AND user_id=?", pid, uid)
    if cur and cur["val"] == val:
        q("DELETE FROM reactions WHERE post_id=? AND user_id=?", pid, uid)
    else:
        q("INSERT OR REPLACE INTO reactions VALUES(?,?,?)", pid, uid, val)
    await cb.answer()
    likes, dis = counts(pid)
    await safe(cb.message.edit_reply_markup,
               reply_markup=post_kb(pid, likes, dis, uid == post["author"] or uid in ADMINS, uid != post["author"]))
    schedule_refresh(pid)


@r.callback_query(F.data.startswith("pd:"))
async def post_delete(cb: CallbackQuery):
    pid, uid = int(cb.data.split(":")[1]), cb.from_user.id
    post = one("SELECT * FROM posts WHERE id=?", pid)
    if not post or post["deleted"]:
        await cb.answer("Пост уже удалён", show_alert=True)
        return
    if uid != post["author"] and uid not in ADMINS:
        await cb.answer("Нет прав", show_alert=True)
        return
    await cb.answer("Пост удалён")
    await delete_post(pid)


# ───────────────────────────── жалобы ─────────────────────────────
def report_text(rid):
    rp = one("SELECT * FROM reports WHERE id=?", rid)
    t = (f"{ce('warn')} <b>Жалоба на пост #{rp['post_id']}</b>\n\n"
         f"От кого: {ulink(rp['reporter'])}\nНа кого: {ulink(rp['culprit'])}")
    if rp["log"]:
        t += f"\n\n<b>Действия:</b>\n{rp['log']}"
    return t


def report_kb(rid):
    rp = one("SELECT * FROM reports WHERE id=?", rid)
    now = time.time()
    rows = []
    for who, lab, tid in (("c", "виновника", rp["culprit"]), ("r", "жалобщика", rp["reporter"])):
        t = U(tid)
        rs = t["restricted_until"] > now
        rows.append([btn(("Снять ограничение" if rs else "⏳ Ограничить") + f" {lab}",
                         f"rp:{rid}:{'unr' if rs else 'rs'}:{who}"),
                     btn(("Разбанить" if t["banned"] else "⛔ Забанить") + f" {lab}", f"rp:{rid}:b:{who}")])
        rows.append([btn(f"Предупредить {lab}", f"rp:{rid}:w:{who}", "info")])
    rows.append([btn("Удалить пост", f"rp:{rid}:dp", "trash", "danger")])
    return kb(*rows)


async def refresh_report(rid):
    for x in allr("SELECT admin_id,msg_id FROM report_msgs WHERE report_id=?", rid):
        await safe(bot.edit_message_text, text=report_text(rid), chat_id=x["admin_id"], message_id=x["msg_id"],
                   reply_markup=report_kb(rid), link_preview_options=NOPREV)


@r.callback_query(F.data.startswith("pw:"))
async def report(cb: CallbackQuery):
    pid, uid = int(cb.data.split(":")[1]), cb.from_user.id
    post = one("SELECT * FROM posts WHERE id=?", pid)
    d = one("SELECT msg_id FROM deliveries WHERE post_id=? AND user_id=?", pid, uid)
    if not post or post["deleted"] or not d:
        await cb.answer("Пост больше недоступен", show_alert=True)
        return
    if uid == post["author"]:
        await cb.answer("Нельзя пожаловаться на свой пост", show_alert=True)
        return
    if one("SELECT 1 FROM reports WHERE post_id=? AND reporter=?", pid, uid):
        await cb.answer("Вы уже отправили жалобу на этот пост", show_alert=True)
        return
    rid = q("INSERT INTO reports(post_id,reporter,culprit,ts) VALUES(?,?,?,?)", pid, uid, post["author"], time.time()).lastrowid
    await cb.answer("⚠️ Жалоба отправлена администраторам", show_alert=True)
    for a in ADMINS:
        c = await safe(bot.copy_message, a, uid, d["msg_id"])
        rp = ReplyParameters(message_id=c.message_id, allow_sending_without_reply=True) if c else None
        s = await send(a, report_text(rid), report_kb(rid), reply_parameters=rp)
        if s:
            q("INSERT INTO report_msgs VALUES(?,?,?)", rid, a, s.message_id)


WARN_C = f"{E['info'][1]} На вас поступило предупреждение. Пожалуйста, выбирайте контент лучше или вскоре придется вас забанить."
WARN_R = f"{E['info'][1]} Пожалуйста, не оставляйте жалоб просто так или вы рискуете уйти в бан."


async def do_warn(uid, kind):
    q("UPDATE users SET warns=warns+1 WHERE id=?", uid)
    t = (WARN_C if kind == "c" else WARN_R).replace(E["info"][1], ce("info"), 1)
    await send(uid, t)


async def do_ban(uid, on):
    q("INSERT OR IGNORE INTO users(id,joined) VALUES(?,?)", uid, time.time())
    q("UPDATE users SET banned=? WHERE id=?", 1 if on else 0, uid)
    await send(uid, f"{ce('cross')} Вы заблокированы в боте." if on else f"{ce('check')} Вы разблокированы. Нажмите /start")


async def do_restrict(uid, secs):
    until = time.time() + secs
    q("UPDATE users SET restricted_until=? WHERE id=?", until, uid)
    await send(uid, f"{ce('warn')} Вы ограничены в публикации постов на {fmt_dur(secs)}")


async def do_unrestrict(uid):
    q("UPDATE users SET restricted_until=0 WHERE id=?", uid)
    await send(uid, f"{ce('check')} Ограничение на публикацию снято.")


def dur_rows(prefix, extra_zero=False):
    ds = [(300, "5 мин"), (1800, "30 мин"), (3600, "1 ч"), (21600, "6 ч"), (86400, "24 ч"),
          (259200, "3 дн"), (604800, "7 дн"), (2592000, "30 дн")]
    btns = [btn(n, f"{prefix}:{s}") for s, n in ds]
    rows = [btns[i:i + 4] for i in range(0, len(btns), 4)]
    if extra_zero:
        rows.append([btn("Сбросить таймер", f"{prefix}:0")])
    return rows


@r.callback_query(F.data.startswith("rp:"))
async def report_action(cb: CallbackQuery):
    if cb.from_user.id not in ADMINS:
        await cb.answer()
        return
    p = cb.data.split(":")
    rid, act = int(p[1]), p[2]
    rp = one("SELECT * FROM reports WHERE id=?", rid)
    if not rp:
        await cb.answer("Жалоба не найдена", show_alert=True)
        return
    adm = uname(U(cb.from_user.id))
    who = p[3] if len(p) > 3 else None
    tid = rp["culprit"] if who == "c" else rp["reporter"]
    lab = "Виновник" if who == "c" else "Жалобщик"
    line = None
    if act == "rs":
        await cb.answer()
        rows = dur_rows(f"rp:{rid}:rt:{who}")
        rows.append([btn("Назад", f"rp:{rid}:bk", "back")])
        await safe(cb.message.edit_reply_markup, reply_markup=kb(*rows))
        return
    if act == "bk":
        await cb.answer()
        await safe(cb.message.edit_reply_markup, reply_markup=report_kb(rid))
        return
    if act == "rt":
        secs = int(p[4])
        await do_restrict(tid, secs)
        line = f"• {lab}: ограничен на {fmt_dur(secs)} ({adm})"
    elif act == "unr":
        await do_unrestrict(tid)
        line = f"• {lab}: ограничение снято ({adm})"
    elif act == "b":
        on = not U(tid)["banned"]
        await do_ban(tid, on)
        line = f"• {lab}: {'забанен навсегда' if on else 'разбанен'} ({adm})"
    elif act == "w":
        await do_warn(tid, who)
        line = f"• {lab}: предупреждён ({adm})"
    elif act == "dp":
        await delete_post(rp["post_id"])
        line = f"• Пост удалён ({adm})"
    await cb.answer("Готово")
    if line:
        q("UPDATE reports SET log=log||? WHERE id=?", line + NL, rid)
        await refresh_report(rid)


# ───────────────────────────── админ-панель ─────────────────────────────
STATUS_RU = {"draft": "черновик", "registration": "идёт регистрация", "running": "идёт",
             "finished": "завершено", "cancelled": "отменено", "aborted": "прервано"}


def panel_text():
    n = one("SELECT COUNT(*) c, COALESCE(SUM(active),0) a FROM users")
    return (f"🛠 <b>Админ-панель Stenka</b>\n\nПользователей: {n['c']} (активных: {n['a']})\n"
            f"Таймер публикации: {fmt_dur(cooldown())}\n"
            f"Публикации: {'⏸ остановлены' if posts_paused() else '▶️ идут'}")


def panel_kb():
    return kb([btn("📢 Рассылка", "a:bc"), btn("↩️ Отозвать рассылку", "a:rv")],
              [btn("✉️ Написать пользователю", "a:dm"), btn("👤 Пользователь", "a:us")],
              [btn("⏱ Таймер публикации", "a:tm"),
               btn("▶️ Возобновить посты" if kget("paused", "0") == "1" else "⏸ Остановить посты", "a:ps")],
              [btn("⚔️ Создать бойню", "a:ev:new:battle"), btn("❓ Создать викторину", "a:ev:new:quiz")],
              [btn("📈 Мои посты", "a:me"), btn("📋 Все события", "a:ev")],
              [btn("💾 База данных", "a:db")],
              [btn("Закрыть", "a:x", "cross")])


async def edit_panel(aid, text, markup=None):
    chat, mid = PANEL.get(aid, (aid, None))
    if mid:
        try:
            await bot.edit_message_text(text, chat_id=chat, message_id=mid, reply_markup=markup,
                                        link_preview_options=NOPREV)
            return
        except TelegramBadRequest as e:
            if "not modified" in str(e):
                return
    s = await send(aid, text, markup)
    if s:
        PANEL[aid] = (s.chat.id, s.message_id)


async def ask(aid, kind, text, **extra):
    ASTATE[aid] = dict(kind=kind, **extra)
    await edit_panel(aid, text, kb([btn("Отмена", "a:home", "back")]))


def resolve(txt):
    t = txt.strip().lstrip("@")
    if t.isdigit():
        q("INSERT OR IGNORE INTO users(id,joined) VALUES(?,?)", int(t), time.time())
        return int(t)
    x = one("SELECT id FROM users WHERE lower(username)=lower(?)", t)
    return x["id"] if x else None


def card(t):
    x = U(t)
    now = time.time()
    lv = level_of(x["posts"])
    link = f"tg://openmessage?user_id={t}"
    lines = [f"👤 <b>{uname(x)}</b> (<a href=\"{link}\">{t}</a>)",
             f"Ник: {h(x['nick']) if x['nick'] else '—'}",
             f"Уровень: {lv} · Постов: {x['posts']} (реально: {x['posts_orig']})",
             f"Бан: {'да' if x['banned'] else 'нет'} · Предупреждений: {x['warns']}"]
    if x["restricted_until"] > now:
        lines.append(f"Ограничен ещё: {fmt_t(x['restricted_until'] - now)}")
    if x["timer_until"] > now:
        lines.append(f"Таймер публикации: {fmt_t(x['timer_until'] - now)}")
    ban = x["banned"]
    rs = x["restricted_until"] > now
    markup = kb(
        [btn("Разбанить" if ban else "⛔ Забанить навсегда", f"a:u:{'unban' if ban else 'ban'}:{t}")],
        [btn("Снять ограничение" if rs else "⏳ Ограничить на время", f"a:u:{'unr' if rs else 'rs'}:{t}")],
        [btn("Предупредить (контент)", f"a:u:w:{t}:c"), btn("Предупредить (жалобы)", f"a:u:w:{t}:r")],
        [btn("⏱ Таймер публикации", f"a:u:tm:{t}")],
        [btn("📈 Накрутить посты", f"a:u:ps:{t}")],
        [btn("♻️ Сбросить на 0", f"a:u:p0:{t}"), btn("↩️ Вернуть исходные", f"a:u:pr:{t}")],
        back_row("a:home"))
    return NL.join(lines), markup


async def show_card(aid, t):
    text, markup = card(t)
    await edit_panel(aid, text, markup)


@r.message(Command("panel"))
async def cmd_panel(m: Message):
    aid = m.from_user.id
    if aid not in ADMINS:
        return
    ASTATE.pop(aid, None)
    s = await m.answer(panel_text(), reply_markup=panel_kb())
    PANEL[aid] = (s.chat.id, s.message_id)


@r.message(Command("battle", "quiz", "events"))
async def cmd_event(m: Message):
    aid = m.from_user.id
    if aid not in ADMINS:
        return
    ASTATE.pop(aid, None)
    cmd = m.text.split()[0][1:].split("@")[0]
    s = await m.answer("⏳")
    PANEL[aid] = (s.chat.id, s.message_id)
    await admin_event_cb(aid, ["a", "ev"] if cmd == "events" else ["a", "ev", "new", cmd])


def export_db():
    data = {"version": 1, "exported": time.time(),
            "users": [dict(x) for x in allr("SELECT * FROM users")],
            "kv": {x["key"]: x["value"] for x in allr("SELECT * FROM kv")},
            "events": [dict(x) for x in allr("SELECT * FROM events")],
            "ev_players": [dict(x) for x in allr("SELECT * FROM ev_players")]}
    return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")


def import_db(raw):
    d = json.loads(raw.decode("utf-8"))
    con.execute("BEGIN")
    try:
        for tbl in ("users", "events", "ev_players"):
            cols = [c[1] for c in con.execute(f"PRAGMA table_info({tbl})")]
            for row in d.get(tbl, []):
                ks = [k for k in row if k in cols]
                con.execute(f"INSERT OR REPLACE INTO {tbl}({','.join(ks)}) VALUES({','.join('?' * len(ks))})",
                            [row[k] for k in ks])
        for k, v in d.get("kv", {}).items():
            con.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (k, v))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return len(d.get("users", []))


async def run_broadcast(aid, src_chat, src_mid):
    ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0")]
    bid = q("INSERT INTO broadcasts(ts,admin,cnt) VALUES(?,?,?)", time.time(), aid, 0).lastrowid
    ok = 0
    for i in range(0, len(ids), 30):
        res = await asyncio.gather(*[safe(bot.copy_message, u, src_chat, src_mid, _uid=u) for u in ids[i:i + 30]],
                                   return_exceptions=True)
        for u, mm in zip(ids[i:i + 30], res):
            if mm and not isinstance(mm, Exception):
                ok += 1
                q("INSERT INTO bc_msgs VALUES(?,?,?)", bid, u, mm.message_id)
    q("UPDATE broadcasts SET cnt=? WHERE id=?", ok, bid)
    await safe(bot.delete_message, src_chat, src_mid)
    await edit_panel(aid, f"✅ Рассылка #{bid} отправлена: {ok} из {len(ids)}.", kb(back_row("a:home")))


@r.callback_query(F.data.startswith("a:"))
async def admin_cb(cb: CallbackQuery):
    aid = cb.from_user.id
    if aid not in ADMINS:
        await cb.answer()
        return
    PANEL[aid] = (cb.message.chat.id, cb.message.message_id)
    p = cb.data.split(":")
    sec = p[1]
    await cb.answer()
    if sec == "home":
        ASTATE.pop(aid, None)
        await edit_panel(aid, panel_text(), panel_kb())
    elif sec == "x":
        ASTATE.pop(aid, None)
        await safe(cb.message.delete)
    elif sec == "bc":
        await ask(aid, "bc", "📢 <b>Рассылка</b>\n\nОтправьте сообщение (текст, фото, видео и т.д.) — оно уйдёт всем пользователям бота.")
    elif sec == "bcgo":
        st = ASTATE.pop(aid, None)
        if st and st.get("kind") == "bc_ok":
            await edit_panel(aid, "⏳ Рассылка идёт…")
            asyncio.create_task(run_broadcast(aid, *st["src"]))
    elif sec == "rv":
        rows = allr("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 8")
        if not rows:
            await edit_panel(aid, "Рассылок пока не было.", kb(back_row("a:home")))
            return
        btns = [[btn(f"#{x['id']} · {datetime.fromtimestamp(x['ts']).strftime('%d.%m %H:%M')} · {x['cnt']} сообщ.",
                     f"a:rvd:{x['id']}")] for x in rows]
        await edit_panel(aid, "↩️ <b>Какую рассылку отозвать?</b> (сообщения удалятся у всех)", kb(*btns, back_row("a:home")))
    elif sec == "rvd":
        bid = int(p[2])
        rows = allr("SELECT user_id,msg_id FROM bc_msgs WHERE bc_id=?", bid)
        await edit_panel(aid, f"⏳ Отзываю рассылку #{bid}…")
        for i in range(0, len(rows), 30):
            await asyncio.gather(*[safe(bot.delete_message, x["user_id"], x["msg_id"]) for x in rows[i:i + 30]],
                                 return_exceptions=True)
        q("DELETE FROM bc_msgs WHERE bc_id=?", bid)
        q("DELETE FROM broadcasts WHERE id=?", bid)
        await edit_panel(aid, f"✅ Рассылка #{bid} отозвана ({len(rows)} сообщ.).", kb(back_row("a:home")))
    elif sec == "dm":
        await ask(aid, "dm_t", "✉️ <b>Написать пользователю</b>\n\nОтправьте @юзернейм или ID получателя.")
    elif sec == "us":
        await ask(aid, "us_t", "👤 <b>Пользователь</b>\n\nОтправьте @юзернейм или ID.")
    elif sec == "me":
        await show_card(aid, aid)
    elif sec == "tm":
        await ask(aid, "tm_g", f"⏱ <b>Таймер публикации</b>\n\nСейчас: {fmt_dur(cooldown())}. Отправьте новое значение в минутах (1–1440).")
    elif sec == "ps":
        kset("paused", "0" if kget("paused", "0") == "1" else "1")
        await edit_panel(aid, panel_text(), panel_kb())
    elif sec == "db":
        await edit_panel(aid, "💾 <b>База данных</b>\n\nСохраняются настройки, уровни, наказания и события. Посты и медиа не хранятся.",
                         kb([btn("📤 Скачать .txt", "a:dbx")], [btn("📥 Импортировать .txt", "a:dbi")], back_row("a:home")))
    elif sec == "dbx":
        name = f"stenka_db_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        await safe(bot.send_document, aid, BufferedInputFile(export_db(), filename=name), caption="💾 Резервная копия базы")
    elif sec == "dbi":
        await ask(aid, "import", "📥 Отправьте файл .txt, полученный из экспорта. Данные объединятся с текущими (совпадающие ID заменятся).")
    elif sec == "u":
        await admin_user_cb(aid, p)
    elif sec == "ev":
        await admin_event_cb(aid, p)
    elif sec == "wz":
        await wiz_cb(aid, p)


async def admin_user_cb(aid, p):
    op, t = p[2], int(p[3])
    arg = p[4] if len(p) > 4 else None
    if op == "ban":
        await do_ban(t, True)
    elif op == "unban":
        await do_ban(t, False)
    elif op == "rs":
        rows = dur_rows(f"a:u:rsd:{t}")
        rows.append(back_row(f"a:u:card:{t}"))
        await edit_panel(aid, "⏳ На какой срок ограничить публикацию?", kb(*rows))
        return
    elif op == "rsd":
        await do_restrict(t, int(arg))
    elif op == "unr":
        await do_unrestrict(t)
    elif op == "w":
        await do_warn(t, arg)
    elif op == "tm":
        rows = dur_rows(f"a:u:tmd:{t}", True)
        rows.append(back_row(f"a:u:card:{t}"))
        await edit_panel(aid, "⏱ Добавить к таймеру публикации (если таймер уже идёт — он продлится):", kb(*rows))
        return
    elif op == "tmd":
        s = int(arg)
        if s == 0:
            q("UPDATE users SET timer_until=0 WHERE id=?", t)
        else:
            q("UPDATE users SET timer_until=MAX(timer_until,?)+? WHERE id=?", time.time(), s, t)
    elif op == "ps":
        await ask(aid, "ps", "📈 Отправьте число — сколько постов выставить (уровень пересчитается).", target=t)
        return
    elif op == "p0":
        q("UPDATE users SET posts=0 WHERE id=?", t)
    elif op == "pr":
        q("UPDATE users SET posts=posts_orig WHERE id=?", t)
    await show_card(aid, t)


# ───────────────────────────── события: мастер ─────────────────────────────
BATTLE_STEPS = [
    dict(k="title", t="text", p="Название события (видно только админам)"),
    dict(k="min_level", t="int", p="Минимальный уровень для участия (1–10)", d=1, lo=1, hi=10),
    dict(k="max_players", t="int", p="Максимум участников. 0 — без лимита. При наборе лимита бойня стартует сразу", d=0, lo=0, hi=100000),
    dict(k="wait_min", t="int", p="Через сколько минут после запуска старт. 0 — не стартовать по времени (только по лимиту или вручную)", d=10, lo=0, hi=10080),
    dict(k="interval", t="int", p="Время между раундами, секунд (5–300)", d=15, lo=5, hi=300),
    dict(k="pause", t="bool", p="Остановить публикацию постов на время бойни?", d=True),
    dict(k="cond", t="opt", p="Дополнительные условия (текст для участников)"),
]
QUIZ_STEPS = [
    dict(k="title", t="text", p="Название викторины (видно только админам)"),
    dict(k="min_level", t="int", p="Минимальный уровень для участия (1–10)", d=1, lo=1, hi=10),
    dict(k="max_players", t="int", p="Максимум участников. 0 — без лимита. При наборе лимита викторина стартует сразу", d=0, lo=0, hi=100000),
    dict(k="wait_min", t="int", p="Через сколько минут после запуска старт. 0 — не стартовать по времени", d=10, lo=0, hi=10080),
    dict(k="qtime", t="int", p="Время на каждый вопрос, секунд (5–120)", d=20, lo=5, hi=120),
    dict(k="pause", t="bool", p="Остановить публикацию постов на время викторины?", d=False),
    dict(k="cond", t="opt", p="Дополнительные условия (текст для участников)"),
]
LAB = {"title": "Название", "min_level": "Мин. уровень", "max_players": "Макс. участников", "wait_min": "Старт через (мин)",
       "interval": "Пауза между раундами (сек)", "qtime": "Время на вопрос (сек)", "pause": "Пауза постов",
       "cond": "Доп. условия"}


def steps_for(t):
    return BATTLE_STEPS if t == "battle" else QUIZ_STEPS


def ev_card(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return "Событие не найдено", kb(back_row("a:ev"))
    c = json.loads(ev["cfg"])
    isb = ev["type"] == "battle"
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    L = [f"{'⚔️ Великая бойня' if isb else '❓ Викторина'} #{eid} — <b>{h(c.get('title'))}</b>",
         f"Статус: {STATUS_RU.get(ev['status'], ev['status'])} · Участников: {cnt}",
         f"Мин. уровень: {c['min_level']} · Макс. участников: {c['max_players'] or '∞'}",
         f"Старт через: {str(c['wait_min']) + ' мин' if c['wait_min'] else 'не по времени'}"]
    if isb:
        L.append(f"Пауза между раундами: {c['interval']} сек")
    else:
        L.append(f"Вопросов: {len(c.get('questions', []))} · Время на вопрос: {c['qtime']} сек")
    L.append(f"Посты на паузе во время события: {'да' if c['pause'] else 'нет'}")
    if c.get("cond"):
        L.append(f"Условия: {h(c['cond'])}")
    st = ev["status"]
    rows = []
    if st == "draft":
        rows += [[btn("🚀 Запустить (разослать созыв)", f"a:ev:go:{eid}")],
                 [btn("✏️ Редактировать", f"a:ev:ed:{eid}"), btn("Удалить", f"a:ev:del:{eid}", "trash", "danger")]]
    elif st == "registration":
        rows += [[btn("▶️ Начать сейчас", f"a:ev:now:{eid}")], [btn("⛔ Отменить событие", f"a:ev:stop:{eid}")]]
    elif st == "running":
        rows += [[btn("⛔ Остановить", f"a:ev:stop:{eid}")]]
    else:
        rows += [[btn("Удалить", f"a:ev:del:{eid}", "trash", "danger")]]
    rows.append([btn("🔄 Обновить", f"a:ev:o:{eid}")])
    rows.append(back_row("a:ev"))
    return NL.join(L), kb(*rows)


async def show_event(aid, eid):
    t, m = ev_card(eid)
    await edit_panel(aid, t, m)


async def admin_event_cb(aid, p):
    op = p[2] if len(p) > 2 else None
    if op is None:
        ASTATE.pop(aid, None)
        rows = allr("SELECT * FROM events ORDER BY id DESC LIMIT 10")
        btns = [[btn(f"{'⚔️' if x['type'] == 'battle' else '❓'} #{x['id']} {json.loads(x['cfg']).get('title', '')[:20]} · {STATUS_RU.get(x['status'])}",
                     f"a:ev:o:{x['id']}")] for x in rows]
        await edit_panel(aid, "⚔️ <b>События</b>\n\nСоздавайте, редактируйте и запускайте масштабные события.",
                         kb(*btns, [btn("➕ Бойня", "a:ev:new:battle"), btn("➕ Викторина", "a:ev:new:quiz")], back_row("a:home")))
        return
    if op == "new":
        t = p[3]
        ASTATE[aid] = dict(kind="wiz", etype=t, eid=None, i=0, cfg={}, single=None, qstage=None)
        await wiz_show(aid)
        return
    eid = int(p[3])
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        await edit_panel(aid, "Событие не найдено.", kb(back_row("a:ev")))
        return
    if op == "o":
        await show_event(aid, eid)
    elif op == "del":
        if ev["status"] in ("registration", "running"):
            await edit_panel(aid, "Сначала остановите событие.", kb(back_row("a:ev")))
            return
        q("DELETE FROM events WHERE id=?", eid)
        q("DELETE FROM ev_players WHERE event_id=?", eid)
        q("DELETE FROM ev_msgs WHERE event_id=?", eid)
        await edit_panel(aid, "🗑 Событие удалено.", kb(back_row("a:ev")))
    elif op == "go":
        res = await launch_event(eid)
        if res:
            await edit_panel(aid, res, kb(back_row("a:ev")))
        else:
            await show_event(aid, eid)
    elif op == "now":
        asyncio.create_task(start_event(eid))
        await asyncio.sleep(0.5)
        await show_event(aid, eid)
    elif op == "stop":
        await stop_event(eid)
        await show_event(aid, eid)
    elif op == "ed":
        if ev["status"] != "draft":
            await edit_panel(aid, "Редактировать можно только черновик.", kb(back_row(f"a:ev:o:{eid}")))
            return
        c = json.loads(ev["cfg"])
        rows = [[btn(f"{LAB[s['k']]}: {c.get(s['k'])}"[:60], f"a:ev:ef:{eid}:{s['k']}")] for s in steps_for(ev["type"])]
        if ev["type"] == "quiz":
            rows.append([btn("❓ Пересоздать вопросы", f"a:ev:eq:{eid}")])
        rows.append(back_row(f"a:ev:o:{eid}"))
        await edit_panel(aid, "✏️ Что изменить?", kb(*rows))
    elif op == "ef":
        key = p[4]
        c = json.loads(ev["cfg"])
        steps = [s for s in steps_for(ev["type"]) if s["k"] == key]
        ASTATE[aid] = dict(kind="wiz", etype=ev["type"], eid=eid, i=0, cfg=c, single=key, steps=steps, qstage=None)
        await wiz_show(aid)
    elif op == "eq":
        c = json.loads(ev["cfg"])
        c["questions"] = []
        ASTATE[aid] = dict(kind="wiz", etype="quiz", eid=eid, i=0, cfg=c, single="questions", qstage="q")
        await wiz_show(aid)


async def wiz_show(aid):
    st = ASTATE[aid]
    st.setdefault("steps", steps_for(st["etype"]))
    if st.get("qstage"):
        return await qwiz_show(aid)
    step = st["steps"][st["i"]]
    total = len(st["steps"])
    head = f"📝 <b>{'Бойня' if st['etype'] == 'battle' else 'Викторина'}</b> — шаг {st['i'] + 1}/{total}"
    rows = []
    if step["t"] == "bool":
        rows.append([btn("Да", "a:wz:yes"), btn("Нет", "a:wz:no")])
    elif step["t"] == "int":
        rows.append([btn(f"По умолчанию: {step['d']}", "a:wz:def")])
    elif step["t"] == "opt":
        rows.append([btn("Пропустить", "a:wz:skip")])
    rows.append([btn("Отмена", "a:ev", "back")])
    note = st.pop("err", None)
    t = f"{head}\n\n{step['p']}" + (f"\n\n⚠️ {note}" if note else "")
    await edit_panel(aid, t, kb(*rows))


async def wiz_set(aid, v):
    st = ASTATE[aid]
    step = st["steps"][st["i"]]
    st["cfg"][step["k"]] = v
    if st.get("single"):
        return await wiz_finish(aid)
    st["i"] += 1
    if st["i"] >= len(st["steps"]):
        if st["etype"] == "quiz":
            st["qstage"] = "q"
            st["cfg"]["questions"] = []
            return await qwiz_show(aid)
        return await wiz_finish(aid)
    await wiz_show(aid)


async def wiz_finish(aid):
    st = ASTATE[aid]
    c = st["cfg"]
    if st["etype"] == "quiz" and not c.get("questions"):
        st["qstage"] = "q"
        st["err"] = "Нужен хотя бы один вопрос."
        return await qwiz_show(aid)
    if st["eid"]:
        q("UPDATE events SET cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), st["eid"])
        eid = st["eid"]
    else:
        c.setdefault("cond", "")
        eid = q("INSERT INTO events(type,status,cfg,created) VALUES(?,?,?,?)", st["etype"], "draft",
                json.dumps(c, ensure_ascii=False), time.time()).lastrowid
    ASTATE.pop(aid, None)
    await show_event(aid, eid)


async def qwiz_show(aid):
    st = ASTATE[aid]
    qs = st["cfg"].setdefault("questions", [])
    stage = st["qstage"]
    cancel = [btn("Отмена", "a:ev", "back")]
    err = st.pop("err", None)
    es = f"\n\n⚠️ {err}" if err else ""
    n = len(qs) + 1
    if stage == "q":
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b> (макс. 9)\n\nОтправьте текст вопроса (до 300 символов).{es}", kb(cancel))
    elif stage == "a":
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b>\n\nОтправьте варианты ответов — каждый с новой строки (от 2 до 10, до 80 символов).{es}", kb(cancel))
    elif stage == "c":
        k = len(st["tmp"]["a"])
        nums = [btn(str(j), f"a:wz:c:{j}") for j in range(1, k + 1)]
        rows = [nums[i:i + 5] for i in range(0, len(nums), 5)]
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b>\n\nКакой вариант правильный? Нажмите номер.{es}", kb(*rows, cancel))
    elif stage == "more":
        row = [btn("✅ Готово", "a:wz:done")]
        if len(qs) < 9:
            row.insert(0, btn("➕ Ещё вопрос", "a:wz:more"))
        await edit_panel(aid, f"✅ Вопрос добавлен. Всего вопросов: {len(qs)}.", kb(row, cancel))


async def wiz_cb(aid, p):
    st = ASTATE.get(aid)
    if not st or st.get("kind") != "wiz":
        return
    op = p[2]
    if st.get("qstage"):
        if op == "c":
            j = int(p[3])
            st["tmp"]["c"] = j - 1
            st["cfg"]["questions"].append(st.pop("tmp"))
            st["qstage"] = "more"
        elif op == "more":
            st["qstage"] = "q"
        elif op == "done":
            st["qstage"] = None
            return await wiz_finish(aid)
        return await qwiz_show(aid)
    step = st["steps"][st["i"]]
    if op == "def":
        return await wiz_set(aid, step["d"])
    if op == "yes":
        return await wiz_set(aid, True)
    if op == "no":
        return await wiz_set(aid, False)
    if op == "skip":
        return await wiz_set(aid, "")


async def wiz_text(aid, txt):
    st = ASTATE[aid]
    if st.get("qstage"):
        stage = st["qstage"]
        if stage == "q":
            if not txt or len(txt) > 300:
                st["err"] = "Вопрос должен быть от 1 до 300 символов."
            else:
                st["tmp"] = {"q": txt, "a": [], "c": 0}
                st["qstage"] = "a"
        elif stage == "a":
            ans = [x.strip() for x in txt.split(NL) if x.strip()]
            if not (2 <= len(ans) <= 10) or any(len(x) > 80 for x in ans):
                st["err"] = "Нужно от 2 до 10 вариантов, каждый до 80 символов."
            else:
                st["tmp"]["a"] = ans
                st["qstage"] = "c"
        elif stage == "c" and txt.isdigit() and 1 <= int(txt) <= len(st["tmp"]["a"]):
            st["tmp"]["c"] = int(txt) - 1
            st["cfg"]["questions"].append(st.pop("tmp"))
            st["qstage"] = "more"
        return await qwiz_show(aid)
    step = st["steps"][st["i"]]
    if step["t"] == "int":
        try:
            v = int(txt)
            assert step["lo"] <= v <= step["hi"]
        except Exception:
            st["err"] = f"Введите целое число от {step['lo']} до {step['hi']}."
            return await wiz_show(aid)
        return await wiz_set(aid, v)
    if step["t"] == "bool":
        st["err"] = "Нажмите «Да» или «Нет»."
        return await wiz_show(aid)
    if not txt and step["t"] == "text":
        st["err"] = "Текст не может быть пустым."
        return await wiz_show(aid)
    await wiz_set(aid, txt[:300])


async def admin_input(m: Message):
    aid = m.from_user.id
    st = ASTATE[aid]
    k = st["kind"]
    txt = (m.text or "").strip()
    if k == "bc":
        n = one("SELECT COUNT(*) c FROM users WHERE active=1 AND banned=0")["c"]
        ASTATE[aid] = dict(kind="bc_ok", src=(m.chat.id, m.message_id))
        await edit_panel(aid, f"📢 Отправить это сообщение {n} пользователям?",
                         kb([btn("✅ Разослать", "a:bcgo")], [btn("Отмена", "a:home", "back")]))
        return
    if k == "import":
        if not m.document:
            await safe(m.delete)
            return
        try:
            f = await bot.get_file(m.document.file_id)
            raw = (await bot.download_file(f.file_path)).read()
            n = import_db(raw)
            ASTATE.pop(aid, None)
            await edit_panel(aid, f"✅ Импорт завершён. Пользователей в файле: {n}.", kb(back_row("a:home")))
        except Exception as e:
            await edit_panel(aid, f"❌ Не удалось импортировать: {h(e)}", kb(back_row("a:home")))
        await safe(m.delete)
        return
    if k == "dm_m":
        c = await safe(bot.copy_message, st["t"], m.chat.id, m.message_id, _uid=st["t"])
        ASTATE.pop(aid, None)
        await safe(m.delete)
        await edit_panel(aid, "✅ Сообщение отправлено." if c else "❌ Не удалось отправить (пользователь заблокировал бота?).",
                         kb(back_row("a:home")))
        return
    await safe(m.delete)
    if k in ("dm_t", "us_t"):
        t = resolve(txt)
        if t is None:
            await ask(aid, k, "❌ Пользователь не найден. Отправьте @юзернейм (из тех, кто писал боту) или числовой ID.")
            return
        if k == "us_t":
            ASTATE.pop(aid, None)
            await show_card(aid, t)
        else:
            await ask(aid, "dm_m", f"✉️ Получатель: {uname(U(t))}. Отправьте сообщение (любого типа).", t=t)
    elif k == "tm_g":
        if txt.isdigit() and 1 <= int(txt) <= 1440:
            kset("cooldown", int(txt) * 60)
            ASTATE.pop(aid, None)
            await edit_panel(aid, panel_text(), panel_kb())
        else:
            await ask(aid, "tm_g", "❌ Введите число минут от 1 до 1440.")
    elif k == "ps":
        t = st["target"]
        if txt.isdigit():
            q("UPDATE users SET posts=? WHERE id=?", int(txt), t)
            ASTATE.pop(aid, None)
            await show_card(aid, t)
        else:
            await ask(aid, "ps", "❌ Нужно число.", target=t)
    elif k == "wiz":
        await wiz_text(aid, txt)


# ───────────────────────────── события: запуск ─────────────────────────────
def conds_text(c):
    parts = []
    if c["min_level"] > 1:
        parts.append(f"уровень не ниже {c['min_level']}")
    if c["max_players"]:
        parts.append(f"максимум участников — {c['max_players']}")
    if c.get("start_at"):
        parts.append("старт по таймеру")
    if c.get("cond"):
        parts.append(h(c["cond"]))
    return "; ".join(parts) if parts else "без ограничений"


def ann_text(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    tail = f"Уже участников: {ce('user')} {cnt}"
    if ev["type"] == "battle":
        return (f"{ce('sword')} <b>Созыв на великую бойню!</b>\n\nЧтобы принять участие нажми кнопку ниже. Внимание! "
                f"При участии в Великой бойне будет использоваться ваш ник в боте. Без ника участвовать нельзя.\n\n"
                f"{ce('info')} Условия: {conds_text(c)}\n\n{tail}")
    return (f"{ce('quiz')} <b>Созыв на викторину!</b> Чтобы принять участие нажми кнопку ниже. Внимание! "
            f"При участии в викторине будет использоваться ваш ник в боте. Без ника участвовать нельзя.\n\n"
            f"{ce('info')} Выбери правильный ответ и нажми кнопку снизу (когда начнется викторина). "
            f"После окончания текущего вопроса они пропадут. Ответ изменить нельзя.\n\n"
            f"{ce('info')} Условия: {conds_text(c)}\n\n{tail}")


def join_kb(eid):
    return kb([btn("Участвовать", f"ev:j:{eid}", "up", "success")])


async def launch_event(eid):
    if CUR or one("SELECT 1 FROM events WHERE status IN ('registration','running')"):
        return "Уже есть активное событие — сначала завершите его."
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    c["start_at"] = time.time() + c["wait_min"] * 60 if c.get("wait_min") else None
    q("UPDATE events SET status='registration', cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), eid)
    q("DELETE FROM ev_players WHERE event_id=?", eid)
    q("DELETE FROM ev_msgs WHERE event_id=?", eid)
    ANN_COUNT[eid] = 0
    asyncio.create_task(announce_event(eid))
    return None


async def announce_event(eid):
    ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0")]
    text = ann_text(eid)
    for i in range(0, len(ids), 30):
        res = await asyncio.gather(*[send(u, text, join_kb(eid)) for u in ids[i:i + 30]], return_exceptions=True)
        for u, mm in zip(ids[i:i + 30], res):
            if mm and not isinstance(mm, Exception):
                q("INSERT INTO ev_msgs VALUES(?,?,?)", eid, u, mm.message_id)


async def close_ann(eid, note):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return
    text = ann_text(eid) + f"\n\n{note}"
    rows = allr("SELECT user_id,msg_id FROM ev_msgs WHERE event_id=?", eid)
    for i in range(0, len(rows), 30):
        await asyncio.gather(*[safe(bot.edit_message_text, text=text, chat_id=x["user_id"], message_id=x["msg_id"],
                                    link_preview_options=NOPREV) for x in rows[i:i + 30]], return_exceptions=True)


async def update_ann(eid):
    text = ann_text(eid)
    rows = allr("SELECT user_id,msg_id FROM ev_msgs WHERE event_id=?", eid)
    for i in range(0, len(rows), 30):
        await asyncio.gather(*[safe(bot.edit_message_text, text=text, chat_id=x["user_id"], message_id=x["msg_id"],
                                    reply_markup=join_kb(eid), link_preview_options=NOPREV) for x in rows[i:i + 30]],
                             return_exceptions=True)


@r.callback_query(F.data.startswith("ev:j:"))
async def ev_join(cb: CallbackQuery):
    eid, uid = int(cb.data.split(":")[2]), cb.from_user.id
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "registration":
        await cb.answer("Регистрация уже закрыта", show_alert=True)
        return
    c = json.loads(ev["cfg"])
    row = U(uid)
    if level_of(row["posts"]) < c["min_level"]:
        await cb.answer(f"Нужен уровень не ниже {c['min_level']}", show_alert=True)
        return
    if not row["nick"]:
        await cb.answer("Для участия нужен игровой ник: Главное меню → Имя → Игровой ник", show_alert=True)
        return
    if one("SELECT 1 FROM ev_players WHERE event_id=? AND user_id=?", eid, uid):
        await cb.answer("Вы уже участвуете ✅", show_alert=True)
        return
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    if c["max_players"] and cnt >= c["max_players"]:
        await cb.answer("Все места заняты", show_alert=True)
        return
    q("INSERT INTO ev_players(event_id,user_id) VALUES(?,?)", eid, uid)
    await cb.answer("✅ Вы участвуете!", show_alert=True)
    if c["max_players"] and cnt + 1 >= c["max_players"]:
        asyncio.create_task(delayed_start(eid))


async def delayed_start(eid):
    await asyncio.sleep(2)
    await start_event(eid)


def display_name(row):
    if row["show_user"] and row["username"]:
        return "@" + row["username"]
    return row["nick"] or row["full_name"] or str(row["id"])


async def start_event(eid):
    global CUR, EV_PAUSE
    if CUR:
        return
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "registration":
        return
    c = json.loads(ev["cfg"])
    ids = [x["user_id"] for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", eid)]
    need = 2 if ev["type"] == "battle" else 1
    if len(ids) < need:
        q("UPDATE events SET status='cancelled' WHERE id=?", eid)
        asyncio.create_task(close_ann(eid, f"{E['info'][1]} Событие отменено: недостаточно участников."))
        for u in ids:
            await send(u, f"{ce('info')} Событие отменено: недостаточно участников.")
        await notify_admins(f"ℹ️ Событие #{eid} отменено: недостаточно участников.")
        return
    q("UPDATE events SET status='running' WHERE id=?", eid)
    players = {}
    for u in ids:
        row = U(u)
        players[u] = dict(name=display_name(row), alive=True, buffs=set(), met=set(), wiz=False, left=False,
                          score=0, ans=None, mid=None, pts=0, uname=uname(row))
    CUR = dict(type=ev["type"], eid=eid, cfg=c, players=players, used=set(), task=None)
    EV_PAUSE = bool(c.get("pause"))
    asyncio.create_task(close_ann(eid, f"{E['info'][1]} Регистрация закрыта."))
    coro = run_battle(CUR) if ev["type"] == "battle" else run_quiz(CUR)
    CUR["task"] = asyncio.create_task(run_wrapper(coro, eid))


async def run_wrapper(coro, eid):
    global CUR, EV_PAUSE
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("Событие упало")
        await notify_admins(f"❌ Событие #{eid} аварийно остановлено (см. логи).")
        q("UPDATE events SET status='aborted' WHERE id=?", eid)
    finally:
        if CUR and CUR["eid"] == eid:
            CUR = None
            EV_PAUSE = False


async def stop_event(eid):
    global CUR, EV_PAUSE
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return
    ids = [x["user_id"] for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", eid)]
    if ev["status"] == "registration":
        q("UPDATE events SET status='cancelled' WHERE id=?", eid)
        asyncio.create_task(close_ann(eid, f"{E['info'][1]} Событие отменено."))
    elif ev["status"] == "running":
        if CUR and CUR["eid"] == eid and CUR["task"]:
            CUR["task"].cancel()
        CUR = None
        EV_PAUSE = False
        q("UPDATE events SET status='cancelled' WHERE id=?", eid)
        for u in ids:
            await send(u, f"{ce('info')} Событие остановлено администрацией. Нажмите /start")


# ───────────────────────────── Великая бойня ─────────────────────────────
BUFFS = {  # ключ: (эмодзи, название, описание, шанс получения за бой, %)
    "revival": ("b_rev", "Возрождение", "если вас убьют, вы сразу возродитесь", 10),
    "bomb": ("b_bomb", "Бомба", "если вас убьют, вы убьёте того, кто вас убил", 20),
    "blessing": ("b_bless", "Благословение", "в следующем бою вы точно выживете", 10),
    "armor": ("b_armor", "Броня", "+10% к шансу победы, если вы остались 1 на 1 с противником", 15),
}


def roll_buffs(p, mult=1):
    got = []
    for k, (_, _, _, ch) in BUFFS.items():
        if k in p["met"]:
            continue
        if random.random() * 100 < ch * mult:
            p["met"].add(k)
            p["buffs"].add(k)
            got.append(k)
    return got


def buff_lines(keys):
    return NL.join(f"{ce(BUFFS[k][0])} <b>Бафф: {BUFFS[k][1]}</b> — {BUFFS[k][2]}" for k in keys)


async def run_battle(st):
    P = st["players"]
    c = st["cfg"]
    intro = (f"{ce('sword')} <b>Великая бойня началась!</b>\n\nУчастников: {ce('user')} {len(P)}\n\n"
             f"Раунд проходит раз в {c['interval']} сек. Публикация постов и меню недоступны, пока вы в игре. "
             f"Выйти можно кнопкой ниже.")
    await asyncio.gather(*[send(u, intro, exit_kb()) for u in P], return_exceptions=True)
    await asyncio.sleep(5)
    while True:
        alive = [u for u, p in P.items() if p["alive"]]
        if len(alive) <= 1:
            break
        await battle_round(st)
        if sum(1 for p in P.values() if p["alive"]) <= 1:
            break
        await asyncio.sleep(c["interval"])
    await finish_battle(st)


async def battle_round(st):
    P, used = st["players"], st["used"]
    nm = lambda u: h(P[u]["name"])

    def alive_ids():
        return [u for u, p in P.items() if p["alive"]]

    def kill(u):
        p = P[u]
        p["alive"] = False
        p["buffs"] = set()
        p["met"] = set()

    # чудо волшебника: 10% за ход, один раз на игрока
    pool = [u for u, p in P.items() if not p["alive"] and not p["wiz"] and not p["left"]]
    if pool and random.random() < 0.10:
        u = random.choice(pool)
        P[u]["alive"] = True
        P[u]["wiz"] = True
        await send(u, f"{ce('clover')} Похоже волшебник Кхгар возродил вас! Вы в игре", exit_kb())
    alive = alive_ids()
    n = len(alive)
    evt = None
    r_ = random.random() * 100
    cum = 0
    for name, ch in (("night", 20), ("double", 10), ("boss", 5), ("allbuff", 1), ("exec", 1)):
        cum += ch
        if r_ < cum:
            evt = name
            break
    if (evt in used) or (evt == "boss" and n < 4) or (evt == "exec" and n < 3) or (evt == "double" and n < 2):
        evt = None
    if evt:
        used.add(evt)
    died, per, extra, head = {}, {}, {}, None
    if evt == "night":
        head = f"{ce('night')} Похоже наступила ночь. Никто вас не видит, вы тоже..."
    elif evt == "double":
        head = f"{ce('double')} <b>Мирная ночь 2×!</b> Если ты получил бафф — значит она помогла."
        for u in alive:
            got = roll_buffs(P[u], 2)
            if got:
                extra[u] = buff_lines(got)
    elif evt == "allbuff":
        head = f"{ce('allbuff')} Мирная ночь. Похоже каждый получил бафф, не так ли?"
        for u in alive:
            opts = [b for b in BUFFS if b not in P[u]["met"]]
            if opts:
                b = random.choice(opts)
                P[u]["met"].add(b)
                P[u]["buffs"].add(b)
                extra[u] = buff_lines([b])
    elif evt == "boss":
        k = min(8, n)
        k -= k % 2
        grp = random.sample(alive, k)
        t1, t2 = grp[:k // 2], grp[k // 2:]
        surv = [random.choice(t1), random.choice(t2)]
        dead = [u for u in grp if u not in surv]
        for u in dead:
            kill(u)
            died[u] = f"{ce('grave')} Похоже вас убил Грагх. Вы выбыли из игры"
        head = (f"{ce('boss')} <b>Настала ночь Грагха!</b> Бойня {k // 2}×{k // 2}.\n"
                f"Погибли: {', '.join(nm(u) for u in dead)}\nВыжили: {', '.join(nm(u) for u in surv)}")
    elif evt == "exec":
        victims = random.sample(alive, n // 2)
        for u in victims:
            kill(u)
            died[u] = f"{ce('grave')} Ночь ужасов забрала вас. Вы выбыли из игры"
        head = (f"{ce('exec')} <b>Ночь ужасов и кошмаров.</b> Половина участников умирает.\n"
                f"Умерли: {', '.join(nm(u) for u in victims)}")
    else:  # обычная дуэль
        a, b = random.sample(alive, 2)
        pa, pb = P[a], P[b]
        got = {a: roll_buffs(pa), b: roll_buffs(pb)}
        ba = "blessing" in pa["buffs"] and "blessing" not in got[a]
        bb = "blessing" in pb["buffs"] and "blessing" not in got[b]
        if ba and not bb:
            win = a
        elif bb and not ba:
            win = b
        else:
            pw = 0.5
            if n == 2:
                aa, ab = "armor" in pa["buffs"], "armor" in pb["buffs"]
                if aa and not ab:
                    pw = 0.6
                elif ab and not aa:
                    pw = 0.4
            win = a if random.random() < pw else b
        if ba:
            pa["buffs"].discard("blessing")
        if bb:
            pb["buffs"].discard("blessing")
        lose = b if win == a else a
        revived = bomb = False
        if "revival" in P[lose]["buffs"]:
            P[lose]["buffs"].discard("revival")
            revived = True
        else:
            had_bomb = "bomb" in P[lose]["buffs"]
            kill(lose)
            died[lose] = f"{ce('grave')} Похоже вас убил {nm(win)}. Вы выбыли из игры"
            if had_bomb and n > 2:
                bomb = True
                kill(win)
                died[win] = f"{ce('grave')} Похоже вас убил {nm(lose)}. Вы выбыли из игры"
        if revived:
            line = f"{ce('gun')} {nm(win)} ударил {nm(lose)}, но {nm(lose)} возродился {ce('b_rev')}"
        else:
            line = f"{ce('gun')} {nm(win)} убил {nm(lose)}"
            if bomb:
                line += f"\n{ce('b_bomb')} {nm(lose)} взорвал бомбу и забрал {nm(win)} с собой"
        cnt = len(alive_ids())
        base = f"{ce('circle')} <b>Вы выжили!</b>\n\n{line}\n\nОсталось игроков: {ce('user')} {cnt}"
        head = base
        if win in alive_ids() and not revived:
            per[win] = f"{ce('kill')} Похоже ты убил {nm(lose)}! Так держать!\n\n" + base
        for u in (a, b):
            if got[u] and P[u]["alive"]:
                extra[u] = buff_lines(got[u])
    jobs = []
    for u in alive_ids():
        t = per.get(u) or head
        if extra.get(u):
            t += NL * 2 + extra[u]
        jobs.append(send(u, t, exit_kb()))
    for u, t in died.items():
        jobs.append(send(u, t))
    await asyncio.gather(*jobs, return_exceptions=True)


async def finish_battle(st):
    global CUR, EV_PAUSE
    P, eid = st["players"], st["eid"]
    alive = [u for u, p in P.items() if p["alive"]]
    q("UPDATE events SET status='finished' WHERE id=?", eid)
    CUR = None
    EV_PAUSE = False
    if not alive:
        await notify_admins(f"{E['sword'][1]} Бойня #{eid} завершилась без победителя.")
        return
    w = alive[0]
    wname = h(P[w]["name"])
    done = f"{ce('sword')} <b>Великая бойня завершена!</b>\n\nПобедитель: {wname}"
    await asyncio.gather(*[send(u, done) for u in P if u != w], return_exceptions=True)
    m = await send(w, f"{ce('win')} Ты выжил! Если ты онлайн, нажми кнопку ниже чтоб мы поняли что ты онлайн. "
                      f"Она действует 10 минут, после этого времени она пропадает. Это нужно для игр на призы.",
                   kb([btn("Подтвердить", f"ev:ok:{eid}", "check", "success")]))
    WIN[w] = (eid, time.time() + 600)
    await notify_admins(f"{ce('sword')} Бойня #{eid} завершена. Победитель: {ulink(w)} (ник: {wname})")
    if m:
        asyncio.create_task(expire_confirm(w, m.message_id))


async def expire_confirm(uid, mid):
    await asyncio.sleep(600)
    await safe(bot.edit_message_reply_markup, chat_id=uid, message_id=mid, reply_markup=None)
    WIN.pop(uid, None)


@r.callback_query(F.data.startswith("ev:ok:"))
async def ev_ok(cb: CallbackQuery):
    uid = cb.from_user.id
    w = WIN.get(uid)
    if not w or time.time() > w[1]:
        await cb.answer("Время подтверждения истекло", show_alert=True)
        await safe(cb.message.edit_reply_markup, reply_markup=None)
        return
    q("UPDATE ev_players SET confirmed=1 WHERE event_id=? AND user_id=?", w[0], uid)
    WIN.pop(uid, None)
    await cb.answer("✅ Подтверждено!", show_alert=True)
    await safe(cb.message.edit_reply_markup, reply_markup=None)
    await notify_admins(f"{ce('check')} Победитель {ulink(uid)} подтвердил, что онлайн (событие #{w[0]}).")


@r.callback_query(F.data == "bt:exit")
async def bt_exit(cb: CallbackQuery):
    uid = cb.from_user.id
    if in_battle(uid):
        p = CUR["players"][uid]
        p["alive"] = False
        p["left"] = True
        p["buffs"] = set()
        await cb.answer("Вы вышли из бойни")
        await safe(cb.message.edit_text, f"{ce('sword')} Вы вышли из Великой бойни. Нажмите /start, чтобы открыть меню.",
                   reply_markup=None)
        STATUS.pop(uid, None)
    else:
        await cb.answer("Вы не участвуете в бойне", show_alert=True)
        await safe(cb.message.edit_reply_markup, reply_markup=None)


# ───────────────────────────── Викторина ─────────────────────────────
def quiz_text(qq, qi, left=None, answered=False, result=None):
    t = (f"Вопрос {qnum(qi + 1)}\n\n<b>{h(qq['q'])}</b>\n\nВозможные ответы:\n\n"
         + NL.join(f"{ce('dash')} {h(a)}" for a in qq["a"]))
    if left is not None:
        t += f"\n\n{ce('timer')} До конца раунда осталось {fmt_t(left)} секунд."
    if answered:
        t += f"\n{ce('check')} Ответ принят"
    if result:
        t += f"\n\n{result}"
    return t


def quiz_kb(eid, qi, k):
    btns = []
    for j in range(1, k + 1):
        icon = f"q{j}" if j <= 9 else "l10"
        btns.append(btn("\u2800" if BTN_ICONS else str(j), f"qz:{eid}:{qi}:{j}", icon if BTN_ICONS else None))
    return kb(*[btns[i:i + 5] for i in range(0, len(btns), 5)])


async def run_quiz(st):
    P, c, eid = st["players"], st["cfg"], st["eid"]
    Q = c["questions"]
    T = c["qtime"]
    intro = (f"{ce('quiz')} <b>Викторина начинается!</b> Вопросов: {len(Q)}. Будьте готовы — "
             f"чем быстрее верный ответ, тем больше очков.")
    await asyncio.gather(*[send(u, intro) for u in P], return_exceptions=True)
    await asyncio.sleep(4)
    for qi, qq in enumerate(Q):
        for p in P.values():
            p["ans"] = None
            p["pts"] = 0
            p["last"] = None
        st.update(q=qi, active=True, t0=time.time(), deadline=time.time() + T)
        markup = quiz_kb(eid, qi, len(qq["a"]))
        first = quiz_text(qq, qi, T)

        async def first_send(u):
            m = await send(u, first, markup)
            P[u]["mid"] = m.message_id if m else None
            P[u]["last"] = first
        await asyncio.gather(*[first_send(u) for u in P], return_exceptions=True)
        st["t0"] = time.time()
        st["deadline"] = st["t0"] + T

        async def tick(u):
            p = P[u]
            if not p["mid"]:
                return
            txt = quiz_text(qq, qi, max(0, st["deadline"] - time.time()), p["ans"] is not None)
            if txt != p["last"]:
                p["last"] = txt
                await safe(bot.edit_message_text, text=txt, chat_id=u, message_id=p["mid"], reply_markup=markup, _uid=u)
        while time.time() < st["deadline"] and not all(p["ans"] is not None for p in P.values()):
            t_start = time.time()
            await asyncio.gather(*[tick(u) for u in P], return_exceptions=True)
            await asyncio.sleep(max(0.05, 1 - (time.time() - t_start)))
        st["active"] = False
        right = qq["a"][qq["c"]]

        async def finish_q(u):
            p = P[u]
            if not p["mid"]:
                return
            if p["ans"] is None:
                res = f"{ce('cross')} Вы не ответили."
            elif p["ans"] - 1 == qq["c"]:
                res = f"{ce('check')} Верно! +{p['pts']} {ce('pts')}"
            else:
                res = f"{ce('cross')} Неверно."
            res += f"\nПравильный ответ: <b>{h(right)}</b>"
            await safe(bot.edit_message_text, text=quiz_text(qq, qi, None, False, res), chat_id=u,
                       message_id=p["mid"], reply_markup=None, _uid=u)
        await asyncio.gather(*[finish_q(u) for u in P], return_exceptions=True)
        await asyncio.sleep(4)
    await finish_quiz(st)


async def finish_quiz(st):
    global CUR, EV_PAUSE
    P, eid = st["players"], st["eid"]
    q("UPDATE events SET status='finished' WHERE id=?", eid)
    CUR = None
    EV_PAUSE = False
    rank = sorted(P.items(), key=lambda kv_: -kv_[1]["score"])
    top = rank[:10]
    body = NL.join(f"{qnum(i + 1)} {h(p['name'])} {ce('dash')} {p['score']} {ce('pts')}" for i, (_, p) in enumerate(top))
    base = f"{ce('quiz')} <b>Викторина завершена!</b>\n\n{body}"
    jobs = []
    for pos, (u, p) in enumerate(rank, 1):
        t = base
        if pos > 10:
            t += f"\n\nВаше место: {pos} {ce('dash')} {p['score']} {ce('pts')}"
        jobs.append(send(u, t))
    await asyncio.gather(*jobs, return_exceptions=True)
    adm = NL.join(f"{i + 1}. {ulink(u)} — {p['score']}" for i, (u, p) in enumerate(rank[:5]))
    await notify_admins(f"{ce('quiz')} Викторина #{eid} завершена. Топ:\n{adm}")


@r.callback_query(F.data.startswith("qz:"))
async def quiz_answer(cb: CallbackQuery):
    _, eid, qi, ans = cb.data.split(":")
    eid, qi, ans, uid = int(eid), int(qi), int(ans), cb.from_user.id
    st = CUR
    if not st or st["type"] != "quiz" or st["eid"] != eid or uid not in st["players"]:
        await cb.answer("Вы не участвуете в этой викторине", show_alert=True)
        return
    if st.get("q") != qi or not st.get("active") or time.time() > st["deadline"]:
        await cb.answer("Время вышло", show_alert=True)
        return
    p = st["players"][uid]
    if p["ans"] is not None:
        await cb.answer("Ответ уже принят — изменить его нельзя", show_alert=True)
        return
    qq = st["cfg"]["questions"][qi]
    T = st["cfg"]["qtime"]
    el = max(0.0, time.time() - st["t0"])
    p["ans"] = ans
    if ans - 1 == qq["c"]:
        bonus = int(round(max(100, min(500, 500 - 400 * el / T))))
        p["pts"] = 1000 + bonus
        p["score"] += p["pts"]
    await cb.answer("Ответ принят ✅")


# ───────────────────────────── планировщик ─────────────────────────────
async def scheduler():
    last = 0
    last_clean = 0
    while True:
        await asyncio.sleep(1)
        try:
            now = time.time()
            ev = one("SELECT * FROM events WHERE status='registration'")
            if ev and CUR is None:
                c = json.loads(ev["cfg"])
                if c.get("start_at") and now >= c["start_at"]:
                    await start_event(ev["id"])
                elif now - last >= 10:
                    last = now
                    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", ev["id"])["c"]
                    if ANN_COUNT.get(ev["id"]) != cnt:
                        ANN_COUNT[ev["id"]] = cnt
                        asyncio.create_task(update_ann(ev["id"]))
            if now - last_clean > 3600:
                last_clean = now
                cut = now - POST_TTL
                q("DELETE FROM deliveries WHERE post_id IN (SELECT id FROM posts WHERE ts<?)", cut)
                q("DELETE FROM reactions WHERE post_id IN (SELECT id FROM posts WHERE ts<?)", cut)
        except Exception:
            log.exception("scheduler")


# ───────────────────────────── общий обработчик сообщений ─────────────────────────────
@r.message(F.chat.type == "private")
async def on_message(m: Message):
    uid = m.from_user.id
    if uid in ASTATE and uid in ADMINS:
        return await admin_input(m)
    if uid in NICKWAIT:
        return await nick_input(m)
    if m.text and m.text.startswith("/"):
        return
    await post_input(m)


@dp.errors()
async def on_error(event):
    exc = event.exception
    if isinstance(exc, TelegramForbiddenError):  # пользователь заблокировал бота — не ошибка
        return True
    if isinstance(exc, TelegramBadRequest) and ("not modified" in str(exc) or "query is too old" in str(exc)):
        return True
    log.error("Необработанная ошибка: %r", exc, exc_info=exc)
    return True


async def main():
    dp.include_router(r)
    for ev in allr("SELECT id FROM events WHERE status='running'"):
        q("UPDATE events SET status='aborted' WHERE id=?", ev["id"])
        for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", ev["id"]):
            await send(x["user_id"], f"{ce('info')} Событие прервано из-за перезапуска бота.")
    asyncio.create_task(scheduler())
    me = await bot.get_me()
    log.info("Бот @%s запущен", me.username)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
