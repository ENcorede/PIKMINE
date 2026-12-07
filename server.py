# -*- coding: utf-8 -*-
"""
Stenka — бот с играми: Викторина и «Бесконечные двери».
Посты удалены. Уровни считаются по победам в играх, лидерборд живёт в сезонах.
Приватные игры создаются для чатов (администраторы чата), команда /gameStenka в группе.

Запуск:
    pip install "aiogram>=3.13"
    export BOT_TOKEN=123:ABC
    python bot.py

Переменные: BOT_TOKEN, DB_PATH (stenka.db), BTN_ICONS=0 (отключить премиум-иконки в кнопках).
"""
import asyncio
import html
import io
import json
import zipfile
import logging
import os
import random
import re
import sqlite3
import time
from datetime import datetime

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest,
                                TelegramForbiddenError, TelegramRetryAfter)
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, InlineQuery, InlineQueryResultPhoto, InputMediaPhoto, URLInputFile,
                           InputTextMessageContent, LinkPreviewOptions, Message)

# ───────────────────────────── конфиг ─────────────────────────────
BOT_TOKEN = (os.getenv("BOT_TOKEN") or os.getenv("TOKEN") or os.getenv("TELEGRAM_BOT_TOKEN")
             or os.getenv("API_TOKEN"))
if not BOT_TOKEN:
    raise SystemExit("Не задана переменная окружения BOT_TOKEN")
ADMINS = {6977407005, 5068550043}
DB_PATH = os.getenv("DB_PATH", "stenka.db")
BTN_ICONS = os.getenv("BTN_ICONS", "1") == "1"
NICK_MAX = 16
LEVELS = [0, 3, 8, 15, 25, 40, 60, 85, 115, 150]  # пороги по общему числу побед
NL = "\n"
MENU_TTL = 600
NICK_TTL = 120
ROOM_T = 15                                       # время «в комнате», сек
PAGE = 6
GAME_TYPES = [("quiz", "Викторина", "quiz"), ("doors", "Бесконечные двери", "dkey")]
GAME_NAME = {"quiz": "Викторина", "doors": "Бесконечные двери"}
WIN_COL = {"quiz": "qwins", "doors": "dwins"}
SEASON_DAYS = [(7, "1 неделя"), (14, "2 недели"), (30, "1 месяц"), (90, "3 месяца"),
               (180, "6 месяцев"), (365, "1 год")]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("stenka")

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
r = Router()
NOPREV = LinkPreviewOptions(is_disabled=True)
BOT_USERNAME = ""
PHOTO = {
    "quiz": "https://i.ibb.co/ccVyphR1/file-000000004f6c8210bd4c6e274c92cc5a.png",
    "doors": "https://i.ibb.co/BK7VZn71/file-00000000a6d48246aa28cc2486eaee93.png",
    "menu": "https://i.ibb.co/SXGv8zVV/file-00000000f4948210902cb6ffa43a1fa2.png",
}

# ───────────────────────────── эмодзи ─────────────────────────────
# (custom_emoji_id или None, запасной символ)
E = {
    "info": ("5240048551400090469", "ℹ️"), "back": ("5362072935966195148", "◀️"),
    "trash": ("5240071516590220464", "🗑"), "check": ("5239965044350952855", "✅"),
    "cross": ("5238018968899331534", "❌"), "brick": ("5237840736346484830", "🧱"),
    "user": ("5238043596241809231", "👤"), "crown": ("5238029646188030781", "👑"),
    "game": ("5238094581798577545", "🏰"), "castle": ("5238094581798577545", "🏰"),
    "board": ("5238016550832743816", "📊"), "quiz": ("5237991038727006423", "❓"),
    "dkey": ("5237972918259986712", "🔑"), "lead": ("5238016550832743816", "📊"),
    "warn": ("5355133243773435190", "⚠️"), "lock": (None, "🔒"), "season": (None, "🏁"),
    "up": ("6041720006973067267", "👍🏻"), "sword": ("5454014806950429357", "⚔️"),
    "dash": ("5253714716429151085", "➖"), "timer": ("5445301658336652166", "⏱"),
    "pts": ("5443095161838008266", "🏅"),
    "l1": ("5240187764175057196", "1⃣"), "l2": ("5237925656439861668", "2⃣"),
    "l3": ("5240272469520066519", "3⃣"), "l4": ("5238183002290303551", "4⃣"),
    "l5": ("5237971367776789507", "5⃣"), "l6": ("5237918501024347705", "6⃣"),
    "l7": ("5238110129580188937", "7⃣"), "l8": ("5237800552632462003", "8⃣"),
    "l9": ("5237930784630812005", "9️⃣"), "l10": ("5238034443666499405", "🔟"),
    "q1": ("5440788313428486222", "1️⃣"), "q2": ("5440694863530061361", "2️⃣"),
    "q3": ("5440786062865626171", "3️⃣"), "q4": ("5440598334140083637", "4️⃣"),
    "q5": ("5440668483840929879", "5️⃣"), "q6": ("5440430306429530298", "6️⃣"),
    "q7": ("5440611356480926409", "7️⃣"), "q8": ("5440437766787721521", "8️⃣"),
    "q9": ("5440367741640928800", "9️⃣"),
    # двери и ресурсы
    "door": ("5235742292635070162", "🚪"), "gdoor": ("5235966309539307880", "🚪"),
    "turn": ("5451732530048802485", "⏳"), "empty": ("5445388468215619925", "🌫"),
    "heart": ("5202186967281862402", "❤️"), "key": ("5274201856459969239", "🔑"),
    # события
    "rat": ("5283220982838864517", "🐀"), "gas": ("5442711762992378909", "☠️"),
    "dark": ("5465643984955120548", "🌑"), "potion": ("5293998404404272267", "🧪"),
    "khark": ("5294421033481167772", "🧪"), "poison": ("5411512278740640309", "☠️"),
    "pancake": ("5373004843210251169", "🥞"), "dbomb": ("5469654973308476699", "💥"),
    "flower": ("5440748683765227563", "🌸"), "gift": ("5424892643760937442", "🎁"),
    "apple": ("5188617516326336097", "🍎"), "balm": ("5368338090660209672", "🩹"),
    "butterfly": ("5233695139423073957", "🦋"), "moon": ("5233185636042684750", "🌕"),
    "peacock": ("5233584247662460255", "🦚"), "seer": ("5228686859663585439", "👁"),
    "gnome": ("4945387415205315532", "🧙"), "scroll": ("5258500400918587241", "📜"),
    "vision": ("5323473579545750037", "🔮"), "titan": ("5326018884539553727", "💪"),
    "dice": ("5384474763827620477", "🎲"), "demon": ("5463335865235288297", "👿"),
    "death": ("5463250708918711044", "💀"), "dmg2": ("5373261050894370026", "⚠️"),
    "mines": ("5465265370703080100", "💣"), "shield": ("5226928895189598791", "🛡"),
    "revenge": ("5375312095346704820", "💀"), "armor_d": ("5373173798633752502", "🛡"),
    "instant": ("5463186335948878489", "🪦"), "victory": ("5373304760776541441", "🏆"),
    "wand": ("5247250550130486334", "🪄"), "doll": ("5251309865455870989", "🧸"),
    "ring": ("5445149053853637789", "💍"), "totem_im": ("5199480046963669703", "🔰"),
    "book": ("5226512880362332956", "📕"), "antidote": ("5294456518500966007", "🧪"),
    "vurd": ("5418142784827732879", "👹"), "gunt": ("5418365775234772273", "🪨"),
    "varl": ("5417919725701214863", "✨"), "kirt": ("5417922603329301325", "🌪"),
    "ist": ("5417960897257711131", "🌌"), "forc": ("5418029354741441009", "🌿"),
    "criz": ("5418360415115585014", "🚪"), "dert": ("5418208553661934373", "🛡"),
    "nameless": ("5418153672569825653", "🫥"), "cat": ("5456557315920518340", "🐈‍⬛"),
    "pumpkin": ("5429095157590926193", "🎃"),
    "win": ("5463071033256848094", "🏆"),
    "totem_k": ("5309830916577708108", "🎯"), "kurh": ("5417947814787326444", "😨"),
    "zuck": ("5418163499454999582", "🔢"), "joe": ("5456555619408437284", "🐱"),
    "murka": ("5454057786688168381", "🐈"), "rick": ("5316514697439092073", "🛸"),
}

ITEM_KEYS_BAG = {"pancake", "wand", "ring", "totem_im", "book", "antidote", "cat", "pumpkin"}
ITEM_WEIGHT = {"antidote": 1, "pancake": 1, "wand": 1, "book": 2, "ring": 2, "totem_im": 3,
               "pumpkin": 3, "cat": 4}


def ce(name):
    i, f = E.get(name, (None, "•"))
    if not i:
        return f
    return f'<tg-emoji emoji-id="{i}">{f}</tg-emoji>'


def btn(text, data, icon=None, style=None):
    kw = {}
    if icon:
        if BTN_ICONS and E[icon][0]:
            kw["icon_custom_emoji_id"] = E[icon][0]
        else:
            text = E[icon][1] + " " + text
    if style:
        kw["style"] = style
    return InlineKeyboardButton(text=text, callback_data=data, **kw)


def ubtn(text, url, icon=None):
    kw = {}
    if icon and BTN_ICONS and E[icon][0]:
        kw["icon_custom_emoji_id"] = E[icon][0]
    elif icon:
        text = E[icon][1] + " " + text
    return InlineKeyboardButton(text=text, url=url, **kw)


def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(x) for x in rows if x])


def back_row(to):
    return [btn("Назад", to, "back")]


# ───────────────────────────── база данных ─────────────────────────────
con = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False)
con.row_factory = sqlite3.Row
con.execute("PRAGMA journal_mode=WAL")
con.executescript("""
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, username TEXT, full_name TEXT, nick TEXT, nick_l TEXT,
 banned INTEGER DEFAULT 0, warns INTEGER DEFAULT 0, active INTEGER DEFAULT 1, joined REAL DEFAULT 0,
 bwins INTEGER DEFAULT 0, qwins INTEGER DEFAULT 0, dwins INTEGER DEFAULT 0, gwins INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT, status TEXT, cfg TEXT,
 created REAL, chat_id INTEGER DEFAULT 0, private INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS ev_players(event_id INTEGER, user_id INTEGER, confirmed INTEGER DEFAULT 0, PRIMARY KEY(event_id,user_id));
CREATE TABLE IF NOT EXISTS ev_msgs(event_id INTEGER, user_id INTEGER, msg_id INTEGER);
CREATE INDEX IF NOT EXISTS i_evm ON ev_msgs(event_id);
CREATE TABLE IF NOT EXISTS broadcasts(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, admin INTEGER, cnt INTEGER);
CREATE TABLE IF NOT EXISTS bc_msgs(bc_id INTEGER, user_id INTEGER, msg_id INTEGER);
CREATE INDEX IF NOT EXISTS i_bcm ON bc_msgs(bc_id);
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, seen REAL);
CREATE TABLE IF NOT EXISTS media(key TEXT PRIMARY KEY, data BLOB, filename TEXT);
CREATE TABLE IF NOT EXISTS seasons(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, start REAL, end REAL,
 status TEXT DEFAULT 'active');
""")


for _sql in ("ALTER TABLE users ADD COLUMN bwins INTEGER DEFAULT 0",
             "ALTER TABLE users ADD COLUMN qwins INTEGER DEFAULT 0",
             "ALTER TABLE users ADD COLUMN dwins INTEGER DEFAULT 0",
             "ALTER TABLE users ADD COLUMN gwins INTEGER DEFAULT 0",
             "ALTER TABLE events ADD COLUMN chat_id INTEGER DEFAULT 0",
             "ALTER TABLE events ADD COLUMN private INTEGER DEFAULT 0"):
    try:
        con.execute(_sql)
    except sqlite3.OperationalError:
        pass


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


def touch_chat(chat):
    q("INSERT INTO chats(id,title,seen) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
      "title=excluded.title, seen=excluded.seen", chat.id, chat.title or "", time.time())


def active_season():
    return one("SELECT * FROM seasons WHERE status='active' ORDER BY id DESC LIMIT 1")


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


def fmt_dt(ts):
    return datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")


def level_of(wins):
    return sum(1 for t in LEVELS if wins >= t)


def uname(row):
    if row is None:
        return "—"
    return "@" + row["username"] if row["username"] else h(row["full_name"] or row["id"])


def ulink(uid):
    row = U(uid)
    return f'{uname(row)} (<code>{uid}</code>)'


def qnum(i):
    if i <= 9:
        return ce(f"q{i}")
    return ce("l10") if i == 10 else f"<b>{i}</b>"


def rank_icon(lv):
    return ce("l" + str(lv)) if lv >= 1 else ""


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
        except Exception as e:
            log.warning("Error: %s", e)
            await asyncio.sleep(1)
    return None


async def send(uid, text, markup=None, **kw):
    return await safe(bot.send_message, uid, text, reply_markup=markup,
                      link_preview_options=NOPREV, _uid=uid, **kw)


async def send_chat(chat_id, text, markup=None):
    return await safe(bot.send_message, chat_id, text, reply_markup=markup, link_preview_options=NOPREV)


async def edit_p(uid, mid, text, markup=None):
    if not mid:
        return
    await safe(bot.edit_message_text, text=text, chat_id=uid, message_id=mid, reply_markup=markup,
               link_preview_options=NOPREV, _uid=uid)


async def notify_admins(text, markup=None):
    for a in ADMINS:
        await send(a, text, markup)


async def is_chat_admin(chat_id, uid):
    if uid in ADMINS:
        return True
    try:
        m = await bot.get_chat_member(chat_id, uid)
        return m.status in ("administrator", "creator")
    except Exception:
        return False


# ───────────────────────────── состояния в памяти ─────────────────────────────
NICKWAIT = {}   # uid -> (chat, msg_id, ts)
MENU = {}       # uid -> {msg_id: ts}
NEW = set()     # новые пользователи, ещё не нажавшие /start
ASTATE = {}     # uid -> состояние ввода
PANEL = {}      # uid -> (chat, msg_id)
WIN = {}        # uid -> (event_id, until)
GAMES = {}      # eid -> состояние идущей игры
ANN_COUNT = {}


def menu_touch(uid, mid):
    MENU.setdefault(uid, {})[mid] = time.time()


def menu_alive(uid, mid):
    t = MENU.get(uid, {}).get(mid)
    return bool(t and time.time() - t < MENU_TTL)


def alive_ids(g):
    return [u for u, p in g["players"].items() if p["alive"]]


def player_game(uid):
    for g in GAMES.values():
        p = g["players"].get(uid)
        if p and p["alive"] and not p.get("left"):
            return g
    return None


def newp(name, un):
    return dict(name=name, uname=un, alive=True, left=False, hp=3, maxhp=3, ans=None, mid=None,
                pts=0, score=0, last=None, keys=0, bag=[], doors_n=3, gold_bonus=0, dark=False,
                vision=False, danger=None, shield=0, armor=False, dmg2=False, x2=False, doll_target=None,
                dert=False, nameseen=False, watch=False, pick=None, doors=[], mg=None, mg_mid=None,
                door_mid=None, deadline=0, mask="")


# ───────────────────────────── тексты и меню ─────────────────────────────
def main_text():
    return (f"{ce('brick')} <b>Главное меню Stenka</b>\n\n"
            f"{ce('game')} Играйте в викторины и «Бесконечные двери», зарабатывайте победы и растите в уровнях.")


def main_kb():
    return kb([btn("Игры", "m:games", "castle")],
              [btn("Приватная игра для чата", "m:priv", "lock")],
              [btn("Лидеры", "m:lead", "board")],
              [btn("Уровень", "m:lvl", "crown")],
              [btn("Игровой ник", "m:nick", "user")])


def games_text():
    return (f"{ce('game')} <b>Игры</b>\n\n"
            f"{ce('quiz')} <b>Викторина</b> — отвечайте быстрее всех.\n"
            f"{ce('dkey')} <b>Бесконечные двери</b> — выбирайте двери и не потеряйте сердца.\n\n"
            f"{ce('info')} Публичные игры создаёт администрация. Чтобы играть, нужен игровой ник. "
            f"Приватную игру для своего чата создают администраторы в главном меню.")


def season_line():
    s = active_season()
    if not s:
        return "Сейчас сезон не идёт. Победы копятся, но лидерборд не сбрасывается."
    return f"{ce('season')} Сезон: {s['name']} (до {fmt_dt(s['end'])})"


def leaders_text():
    def top(col):
        rows = allr(f"SELECT nick, full_name, {col} w FROM users WHERE {col}>0 ORDER BY {col} DESC, id LIMIT 3")
        if not rows:
            return "Пока нет победителей"
        return NL.join(f"{i}. {h(x['nick'] or x['full_name'])} — {x['w']} {pl(x['w'], 'победа', 'победы', 'побед')}"
                       for i, x in enumerate(rows, 1))
    return (f"{ce('board')} <b>Лидеры</b>\n{season_line()}\n\n"
            f"{ce('quiz')} <b>Викторина</b>\n{top('qwins')}\n\n"
            f"{ce('dkey')} <b>Бесконечные двери</b>\n{top('dwins')}")


def lvl_text(wins):
    lv = level_of(wins)
    if lv < len(LEVELS):
        need = LEVELS[lv] - wins
        nxt = f"До следующего уровня {need} {pl(need, 'победа', 'победы', 'побед')}"
    else:
        nxt = "Вы достигли максимального уровня"
    return (f"{ce('crown')} <b>Мой уровень</b>\n\nТекущий уровень: {rank_icon(lv) or '—'}\n"
            f"Побед в играх: {wins}\n{nxt}\n\n"
            f"{ce('info')} Уровень растёт за победы в любых играх. Сезонные победы обнуляются, уровень — нет.")


def nick_text(row, note=None):
    cur = h(row["nick"]) if row["nick"] else "не задан"
    t = (f"{ce('user')} <b>Игровой ник</b>\n\nТекущий ник: <b>{cur}</b>\n\n"
         f"{ce('info')} Ник используется в играх. Отправьте новый ник сообщением — до {NICK_MAX} символов.")
    if note:
        t += f"\n\n{note}"
    return t


def nick_kb(row):
    rows = []
    if row["nick"]:
        rows.append([btn("Удалить ник", "m:nickdel", "trash")])
    rows.append(back_row("m:main"))
    return kb(*rows)


async def show(cb, text, markup, screen=None):
    img = photo_src(screen)
    has_photo = bool(cb.message.photo)
    try:
        if img is not None and has_photo:
            await cb.message.edit_media(InputMediaPhoto(media=img, caption=text, parse_mode=ParseMode.HTML),
                                        reply_markup=markup)
            return
        if img is None and not has_photo:
            await cb.message.edit_text(text, reply_markup=markup, link_preview_options=NOPREV)
            return
    except TelegramBadRequest as e:
        if "not modified" in str(e):
            return
    m = await send_screen(cb.message.chat.id, screen, text, markup)
    if m:
        menu_touch(cb.from_user.id, m.message_id)
    await safe(cb.message.delete)


# ───────────────────────────── middleware ─────────────────────────────
class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = event.from_user
        if not u or u.is_bot:
            return
        is_cb = isinstance(event, CallbackQuery)
        msg = event.message if is_cb else event
        chat = msg.chat if msg else None
        if chat is None:
            return
        if chat.type != "private":
            if chat.type in ("group", "supergroup") and not is_cb:
                touch_chat(chat)
                return await handler(event, data)
            if is_cb:
                d = event.data or ""
                if d.startswith(("ev:j:", "ev:go:")):
                    return await handler(event, data)
                return await event.answer()
            return
        if U(u.id) is None:
            NEW.add(u.id)
        touch(u)
        row = U(u.id)
        adm = u.id in ADMINS
        if row["banned"] and not adm:
            if is_cb:
                await event.answer("⛔ Вы заблокированы в боте", show_alert=True)
            else:
                await send(u.id, f"{ce('cross')} Вы заблокированы в боте.")
            return
        g = player_game(u.id)
        if g and not (adm and u.id in ASTATE):
            d = (event.data or "") if is_cb else ""
            allowed = is_cb and d.split(":")[0] in ("dr", "mg", "use", "dl", "qz", "ev")
            if not allowed:
                if is_cb:
                    await event.answer("Вы в игре", show_alert=False)
                else:
                    await send(u.id, f"{ce('info')} Вы участвуете в игре «{GAME_NAME[g['type']]}». "
                                     f"Меню сейчас недоступно.", kb([btn("Выйти из игры", "dr:x", "cross", "danger")]))
                return
        return await handler(event, data)


dp.message.outer_middleware(Gate())
dp.callback_query.outer_middleware(Gate())


# ───────────────────────────── команды и меню ─────────────────────────────
@r.message(CommandStart())
async def cmd_start(m: Message, command: CommandObject):
    uid = m.from_user.id
    if m.chat.type != "private":
        return
    NICKWAIT.pop(uid, None)
    arg = (command.args or "").strip()
    if arg.startswith("cfg_"):  # мастер приватной игры из группы
        parts = arg.split("_")
        if len(parts) == 3 and parts[1] in dict((t, 1) for t, _, _ in GAME_TYPES) and re.fullmatch(r"-?\d+", parts[2]):
            chat_id = int(parts[2])
            if not await is_chat_admin(chat_id, uid):
                return await send(uid, f"{ce('cross')} Вы не администратор этого чата.")
            return await start_private_wizard(uid, parts[1], chat_id, None)
    s = await send_screen(uid, "menu", main_text(), main_kb())
    if s:
        menu_touch(uid, s.message_id)
    if arg.startswith("ev_") and arg[3:].isdigit():
        NEW.discard(uid)
        eid = int(arg[3:])
        ev = one("SELECT id, status FROM events WHERE id=?", eid)
        if not ev or ev["status"] != "registration":
            await send(uid, f"{ce('info')} Сейчас нельзя вступить в игру.")
        else:
            a = await send_ann_pm(uid, eid, join_kb(eid))
            if a:
                q("INSERT INTO ev_msgs VALUES(?,?,?)", eid, uid, a.message_id)
    elif uid in NEW:
        NEW.discard(uid)
        ev = one("SELECT id FROM events WHERE status='registration' AND private=0")
        if ev:
            a = await send_ann_pm(uid, ev["id"], join_kb(ev["id"]))
            if a:
                q("INSERT INTO ev_msgs VALUES(?,?,?)", ev["id"], uid, a.message_id)


@r.callback_query(F.data.startswith("m:"))
async def menu(cb: CallbackQuery):
    uid = cb.from_user.id
    act = cb.data[2:]
    if not menu_alive(uid, cb.message.message_id):
        await cb.answer("Меню устарело — нажмите /start", show_alert=True)
        return await safe(cb.message.edit_text, f"{ce('info')} Меню устарело. Нажмите /start.", reply_markup=None)
    menu_touch(uid, cb.message.message_id)
    if act != "nick":
        NICKWAIT.pop(uid, None)
    row = U(uid)
    await cb.answer()
    if act == "main":
        await show(cb, main_text(), main_kb(), "menu")
    elif act == "games":
        await show(cb, games_text(), kb(back_row("m:main")), "games")
    elif act == "lead":
        await show(cb, leaders_text(), kb(back_row("m:main")), "leaders")
    elif act == "lvl":
        await show(cb, lvl_text(row["gwins"]), kb(back_row("m:main")), "level")
    elif act == "nick":
        NICKWAIT[uid] = (cb.message.chat.id, cb.message.message_id, time.time())
        await show(cb, nick_text(row), nick_kb(row), "nick")
    elif act == "nickdel":
        q("UPDATE users SET nick=NULL, nick_l=NULL WHERE id=?", uid)
        row = U(uid)
        NICKWAIT[uid] = (cb.message.chat.id, cb.message.message_id, time.time())
        await show(cb, nick_text(row, f"{ce('check')} Ник удалён."), nick_kb(row), "nick")
    elif act == "priv":
        await priv_chats_menu(cb)


async def priv_chats_menu(cb):
    uid = cb.from_user.id
    rows = []
    for c in allr("SELECT id, title FROM chats ORDER BY seen DESC LIMIT 40"):
        if len(rows) >= 10:
            break
        if await is_chat_admin(c["id"], uid):
            rows.append([btn(c["title"] or str(c["id"])[:30], f"pc:{c['id']}", "user")])
    if not rows:
        text = (f"{ce('lock')} Приватная игра создаётся для чата, где вы администратор и где есть бот.\n\n"
                f"Добавьте бота в чат и напишите там /gameStenka.")
    else:
        text = f"{ce('lock')} <b>Приватная игра</b>\n\nВыберите чат, где вы администратор:"
    await show(cb, text, kb(*rows, back_row("m:main")), "priv")


@r.callback_query(F.data.startswith("pc:"))
async def priv_pick_chat(cb: CallbackQuery):
    uid = cb.from_user.id
    chat_id = int(cb.data.split(":")[1])
    if not await is_chat_admin(chat_id, uid):
        return await cb.answer("Вы не администратор этого чата", show_alert=True)
    await cb.answer()
    rows = [[btn(name, f"pt:{chat_id}:{t}", icon)] for t, name, icon in GAME_TYPES]
    await show(cb, f"{ce('lock')} Какую приватную игру создать?", kb(*rows, back_row("m:priv")))


@r.callback_query(F.data.startswith("pt:"))
async def priv_pick_type(cb: CallbackQuery):
    uid = cb.from_user.id
    _, chat_id, t = cb.data.split(":")
    chat_id = int(chat_id)
    if not await is_chat_admin(chat_id, uid):
        return await cb.answer("Вы не администратор этого чата", show_alert=True)
    await cb.answer()
    await start_private_wizard(uid, t, chat_id, (cb.message.chat.id, cb.message.message_id))


@r.callback_query(F.data.startswith("pp:"))
async def priv_publish(cb: CallbackQuery):
    uid = cb.from_user.id
    eid = int(cb.data.split(":")[1])
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "draft" or not ev["private"]:
        return await cb.answer("Уже опубликовано или не найдено", show_alert=True)
    if not await is_chat_admin(ev["chat_id"], uid):
        return await cb.answer("Нет прав", show_alert=True)
    await cb.answer()
    err = await launch_event(eid)
    if err:
        return await safe(cb.message.edit_text, f"{ce('info')} {err}", reply_markup=None)
    await safe(cb.message.edit_text, f"{ce('check')} Игра опубликована в чате. Участники нажимают «Участвовать» там же.",
               reply_markup=None)


@r.message(F.chat.type == "private", F.text.regexp(re.compile(r"^/gamestenka", re.I)))
async def gamestenka_private(m: Message):
    await send(m.from_user.id, f"{ce('info')} Команда /gameStenka работает в группе, где вы администратор.")


@r.message(F.chat.type.in_({"group", "supergroup"}), F.text.regexp(re.compile(r"^/gamestenka(@\w+)?\b", re.I)))
async def cmd_game_stenka(m: Message):
    touch_chat(m.chat)
    if not await is_chat_admin(m.chat.id, m.from_user.id):
        return await m.reply("Команда доступна только администраторам чата.")
    rows = [[ubtn(name, f"https://t.me/{BOT_USERNAME}?start=cfg_{t}_{m.chat.id}", icon)]
            for t, name, icon in GAME_TYPES]
    await m.reply(f"{ce('game')} <b>Созыв игры в этом чате</b>\n\nВыберите игру. Настройка откроется в личке бота, "
                  f"после этого игру можно опубликовать здесь.",
                  reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


# ───────────────────────────── ник ─────────────────────────────
async def nick_input(m: Message):
    uid = m.from_user.id
    chat, mid, _ts = NICKWAIT[uid]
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
        NICKWAIT[uid] = (chat, mid, time.time())
    try:
        try:
            await bot.edit_message_caption(caption=nick_text(row, note), chat_id=chat, message_id=mid,
                                           reply_markup=nick_kb(row))
        except TelegramBadRequest:
            await bot.edit_message_text(nick_text(row, note), chat_id=chat, message_id=mid,
                                        reply_markup=nick_kb(row), link_preview_options=NOPREV)
    except TelegramBadRequest:
        pass


# ───────────────────────────── админ-панель ─────────────────────────────
STATUS_RU = {"draft": "черновик", "registration": "идёт регистрация", "running": "идёт",
             "finished": "завершено", "cancelled": "отменено", "aborted": "прервано"}


def panel_text():
    n = one("SELECT COUNT(*) c, COALESCE(SUM(active),0) a FROM users")
    s = active_season()
    se = f"{s['name']} (до {fmt_dt(s['end'])})" if s else "нет"
    return f"🛠 <b>Админ-панель Stenka</b>\n\nПользователей: {n['c']} (активных: {n['a']})\nСезон: {se}"


def panel_kb():
    return kb([btn("📢 Рассылка", "a:bc"), btn("↩️ Отозвать рассылку", "a:rv")],
              [btn("✉️ Написать пользователю", "a:dm"), btn("👤 Пользователь", "a:us")],
              [btn("❓ Викторина", "a:ev:new:quiz", "quiz"), btn("Двери", "a:ev:new:doors", "dkey")],
              [btn("📋 Все события", "a:ev:p:0")],
              [btn("🏁 Сезон", "a:se")],
              [btn("🖼 Картинки", "a:img")],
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
    ban = x["banned"]
    lines = [f"👤 <b>{uname(x)}</b> (<code>{t}</code>)",
             f"Ник: {h(x['nick']) if x['nick'] else '—'}",
             f"Уровень: {level_of(x['gwins'])} · Побед всего: {x['gwins']}",
             f"Бан: {'да' if ban else 'нет'} · Предупреждений: {x['warns']}"]
    markup = kb(
        [btn("Разбанить" if ban else "⛔ Забанить навсегда", f"a:u:{'unban' if ban else 'ban'}:{t}")],
        [btn("Предупредить", f"a:u:w:{t}")],
        back_row("a:home"))
    return NL.join(lines), markup


async def show_card(aid, t):
    text, markup = card(t)
    await edit_panel(aid, text, markup)


@r.message(F.chat.type == "private", F.text.regexp(re.compile(r"^/panel")))
async def cmd_panel(m: Message):
    aid = m.from_user.id
    if aid not in ADMINS:
        return
    ASTATE.pop(aid, None)
    s = await m.answer(panel_text(), reply_markup=panel_kb())
    PANEL[aid] = (s.chat.id, s.message_id)


@r.message(F.chat.type == "private", F.text.regexp(re.compile(r"^/(quiz|doors|events)\b")))
async def cmd_event(m: Message):
    aid = m.from_user.id
    if aid not in ADMINS:
        return
    ASTATE.pop(aid, None)
    cmd = m.text.split()[0][1:].split("@")[0].lower()
    s = await m.answer("⏳")
    PANEL[aid] = (s.chat.id, s.message_id)
    if cmd == "events":
        await admin_event_cb(aid, ["a", "ev", "p", "0"])
    else:
        await admin_event_cb(aid, ["a", "ev", "new", cmd])


def export_db(media_index=None):
    data = {"version": 3, "exported": time.time(),
            "users": [dict(x) for x in allr("SELECT * FROM users")],
            "kv": {x["key"]: x["value"] for x in allr("SELECT * FROM kv")},
            "events": [dict(x) for x in allr("SELECT * FROM events")],
            "ev_players": [dict(x) for x in allr("SELECT * FROM ev_players")],
            "chats": [dict(x) for x in allr("SELECT * FROM chats")],
            "seasons": [dict(x) for x in allr("SELECT * FROM seasons")],
            "media": media_index or []}
    return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")


def import_db(raw):
    return import_data(json.loads(raw.decode("utf-8")))


def import_data(d):
    con.execute("BEGIN")
    try:
        for tbl in ("users", "events", "ev_players", "chats", "seasons"):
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


# ── рассылки ──
BC = {}  # aid -> черновик рассылки (текст с сущностями или ссылка на медиа)


def audience_ids(aud):
    ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0")]
    if aud == "not":
        ev = one("SELECT id FROM events WHERE status IN ('registration','running') ORDER BY id DESC LIMIT 1")
        if ev:
            inside = {x["user_id"] for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", ev["id"])}
            ids = [u for u in ids if u not in inside]
    return ids


def export_zip():
    index = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for row in allr("SELECT key, data, filename FROM media"):
            index.append({"key": row["key"], "filename": row["filename"], "null": row["data"] is None})
            if row["data"] is not None:
                z.writestr(f"media/{row['key']}", bytes(row["data"]))
        z.writestr("stenka_db.txt", export_db(index))
    return buf.getvalue()


def import_zip(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        d = json.loads(z.read("stenka_db.txt").decode("utf-8"))
        n = import_data(d)
        for item in d.get("media", []):
            if item.get("null"):
                set_media(item["key"], None, None)
            else:
                set_media(item["key"], z.read(f"media/{item['key']}"), item.get("filename"))
    PHOTO_ID.clear()
    return n


async def run_broadcast(aid, draft):
    ids = audience_ids(draft["aud"])
    bid = q("INSERT INTO broadcasts(ts,admin,cnt) VALUES(?,?,?)", time.time(), aid, 0).lastrowid
    ok = 0
    for i in range(0, len(ids), 30):
        jobs = []
        for u in ids[i:i + 30]:
            if draft.get("text") is not None:
                jobs.append(safe(bot.send_message, u, draft["text"], parse_mode=ParseMode.HTML,
                                 link_preview_options=NOPREV, _uid=u))
            else:
                jobs.append(safe(bot.copy_message, u, draft["chat"], draft["mid"], _uid=u))
        res = await asyncio.gather(*jobs, return_exceptions=True)
        for u, mm in zip(ids[i:i + 30], res):
            if mm and not isinstance(mm, Exception):
                ok += 1
                q("INSERT INTO bc_msgs VALUES(?,?,?)", bid, u, mm.message_id)
    q("UPDATE broadcasts SET cnt=? WHERE id=?", ok, bid)
    await edit_panel(aid, f"✅ Рассылка #{bid} отправлена: {ok} из {len(ids)}.", kb(back_row("a:home")))


@r.callback_query(F.data.startswith("a:"))
async def admin_cb(cb: CallbackQuery):
    aid = cb.from_user.id
    p = cb.data.split(":")
    sec = p[1]
    if sec == "wz":  # мастер настройки: доступен администратору и мастеру приватной игры
        await cb.answer()
        return await wiz_cb(aid, p)
    if aid not in ADMINS:
        await cb.answer()
        return
    PANEL[aid] = (cb.message.chat.id, cb.message.message_id)
    await cb.answer()
    if sec == "home":
        ASTATE.pop(aid, None)
        await edit_panel(aid, panel_text(), panel_kb())
    elif sec == "x":
        ASTATE.pop(aid, None)
        await safe(cb.message.delete)
    elif sec == "bc":
        await ask(aid, "bc", "📢 <b>Рассылка</b>\n\nОтправьте сообщение (текст с премиум-эмодзи, фото, видео и т.д.).")
    elif sec == "bca":  # выбор аудитории
        draft = BC.get(aid)
        if not draft:
            return await edit_panel(aid, "Черновик рассылки не найден.", kb(back_row("a:home")))
        draft["aud"] = p[2]
        n = len(audience_ids(draft["aud"]))
        label = "всем пользователям" if draft["aud"] == "all" else "тем, кто не участвует в текущем событии"
        await edit_panel(aid, f"📢 Отправить {label}: {n} получателям?",
                         kb([btn("✅ Разослать", "a:bcgo", "check")], [btn("Отмена", "a:home", "back")]))
    elif sec == "bcgo":
        draft = BC.pop(aid, None)
        if draft:
            ASTATE.pop(aid, None)
            await edit_panel(aid, "⏳ Рассылка идёт…")
            asyncio.create_task(run_broadcast(aid, draft))
    elif sec == "rv":
        rows = allr("SELECT * FROM broadcasts ORDER BY id DESC LIMIT 8")
        if not rows:
            await edit_panel(aid, "Рассылок пока не было.", kb(back_row("a:home")))
            return
        btns = [[btn(f"#{x['id']} · {datetime.fromtimestamp(x['ts']).strftime('%d.%m %H:%M')} · {x['cnt']} сообщ.",
                     f"a:rvd:{x['id']}")] for x in rows]
        await edit_panel(aid, "↩️ <b>Какую рассылку отозвать?</b>", kb(*btns, back_row("a:home")))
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
    elif sec == "db":
        await edit_panel(aid, "💾 <b>База данных</b>\n\nСохраняются настройки, победы, наказания, события и сезоны.",
                         kb([btn("📤 Скачать .txt", "a:dbx")], [btn("📥 Импортировать .txt", "a:dbi")], back_row("a:home")))
    elif sec == "dbx":
        name = f"stenka_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        await safe(bot.send_document, aid, BufferedInputFile(export_zip(), filename=name), caption="💾 Резервная копия (ZIP: база и картинки)")
    elif sec == "dbi":
        await ask(aid, "import", "📥 Отправьте ZIP-архив из экспорта (или .txt). Данные объединятся с текущими.")
    elif sec == "u":
        await admin_user_cb(aid, p)
    elif sec == "ev":
        await admin_event_cb(aid, p)
    elif sec == "se":
        await admin_season_cb(aid, p)
    elif sec == "img":
        await admin_img_cb(aid, p)


async def admin_user_cb(aid, p):
    op, t = p[2], int(p[3])
    arg = p[4] if len(p) > 4 else None
    if op == "ban":
        await do_ban(t, True)
    elif op == "unban":
        await do_ban(t, False)
    elif op == "w":
        await do_warn(t, arg)
    await show_card(aid, t)


async def do_ban(uid, on):
    q("INSERT OR IGNORE INTO users(id,joined) VALUES(?,?)", uid, time.time())
    q("UPDATE users SET banned=? WHERE id=?", 1 if on else 0, uid)
    await send(uid, f"{ce('cross')} Вы заблокированы в боте." if on else f"{ce('check')} Вы разблокированы. Нажмите /start")


async def do_warn(uid, kind=None):
    q("UPDATE users SET warns=warns+1 WHERE id=?", uid)
    await send(uid, f"{ce('info')} На вас поступило предупреждение. Соблюдайте правила игр.")


# ── сезоны ──
async def admin_img_cb(aid, p):
    op = p[2] if len(p) > 2 else "list"
    if op == "list":
        rows = []
        for key, name in SCREEN_NAMES.items():
            row = media_row(key)
            if row is None:
                st = "стандарт" if key in PHOTO else "нет"
            elif row["data"] is None:
                st = "без картинки"
            else:
                st = "своя"
            rows.append([btn(f"{name}: {st}", f"a:img:k:{key}")])
        await edit_panel(aid, "🖼 <b>Картинки</b>\n\nНажмите экран, чтобы загрузить, убрать или вернуть стандартную.",
                         kb(*rows, back_row("a:home")))
    elif op == "k":
        key = p[3]
        await edit_panel(aid, f"🖼 <b>{SCREEN_NAMES[key]}</b>", kb(
            [btn("📷 Загрузить картинку", f"a:img:up:{key}")],
            [btn("🚫 Без картинки", f"a:img:none:{key}")],
            [btn("♻️ Вернуть стандартную", f"a:img:def:{key}")],
            back_row("a:img")))
    elif op == "up":
        key = p[3]
        await ask(aid, "img", f"📷 Отправьте фото для «{SCREEN_NAMES[key]}» (не файлом). Оно сохранится в базе.", key=key)
    elif op == "none":
        key = p[3]
        set_media(key, None, None)
        PHOTO_ID.pop(key, None)
        await admin_img_cb(aid, ["a", "img", "k", key])
    elif op == "def":
        key = p[3]
        q("DELETE FROM media WHERE key=?", key)
        PHOTO_ID.pop(key, None)
        await admin_img_cb(aid, ["a", "img", "k", key])


def season_expire_check():
    s = active_season()
    if s and time.time() >= s["end"]:
        q("UPDATE users SET qwins=0, dwins=0, bwins=0")
        q("UPDATE seasons SET status='finished' WHERE id=?", s["id"])
        asyncio.create_task(notify_admins(f"🏁 Сезон «{s['name']}» завершился. Лидерборд обнулён, уровни сохранены."))


# ── мастер настройки (викторина, двери) ──
QUIZ_STEPS = [
    dict(k="title", t="text", p="Название викторины (видно только администраторам)"),
    dict(k="min_level", t="int", p="Минимальный уровень для участия (1–10)", d=1, lo=1, hi=10),
    dict(k="max_players", t="int", p="Максимум участников. 0 — без лимита. При наборе лимита викторина стартует сразу", d=0, lo=0, hi=100000),
    dict(k="wait_min", t="int", p="Через сколько минут после публикации старт. 0 — не по времени", d=10, lo=0, hi=10080),
    dict(k="qtime", t="int", p="Время на каждый вопрос, секунд (5–120)", d=20, lo=5, hi=120),
    dict(k="cond", t="opt", p="Дополнительные условия (текст для участников)"),
]
DOORS_STEPS = [
    dict(k="title", t="text", p="Название игры (видно только администраторам)"),
    dict(k="min_level", t="int", p="Минимальный уровень для участия (1–10)", d=1, lo=1, hi=10),
    dict(k="max_players", t="int", p="Максимум участников. 0 — без лимита", d=0, lo=0, hi=100000),
    dict(k="wait_min", t="int", p="Через сколько минут после публикации старт. 0 — не по времени", d=10, lo=0, hi=10080),
    dict(k="round", t="int", p="Время на выбор двери, секунд (от 5 до 25)", d=15, lo=5, hi=25),
    dict(k="cond", t="opt", p="Дополнительные условия (текст для участников)"),
]
LAB = {"title": "Название", "min_level": "Мин. уровень", "max_players": "Макс. участников",
       "wait_min": "Старт через (мин)", "qtime": "Время на вопрос (сек)", "round": "Время на ход (сек)",
       "cond": "Доп. условия"}
STEPS = {"quiz": QUIZ_STEPS, "doors": DOORS_STEPS}


def ev_card(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return "Событие не найдено", kb(back_row("a:ev:p:0"))
    c = json.loads(ev["cfg"])
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    L = [f"{ce('quiz') if ev['type'] == 'quiz' else ce('dkey')} {GAME_NAME[ev['type']]} #{eid} — <b>{h(c.get('title'))}</b>",
         f"Статус: {STATUS_RU.get(ev['status'], ev['status'])} · Участников: {cnt}"
         + (f" · приватная (чат {ev['chat_id']})" if ev["private"] else ""),
         f"Мин. уровень: {c['min_level']} · Макс. участников: {c['max_players'] or '∞'}",
         f"Старт через: {str(c['wait_min']) + ' мин' if c['wait_min'] else 'не по времени'}"]
    if ev["type"] == "quiz":
        L.append(f"Вопросов: {len(c.get('questions', []))} · Время на вопрос: {c['qtime']} сек")
    else:
        L.append(f"Время на ход: {c['round']} сек")
    if c.get("cond"):
        L.append(f"Условия: {h(c['cond'])}")
    st = ev["status"]
    if st == "registration" and not ev["private"] and BOT_USERNAME:
        L.append(f"🔗 Ссылка-приглашение:\n<code>https://t.me/{BOT_USERNAME}?start=ev_{eid}</code>")
    rows = []
    if st == "draft":
        if ev["type"] == "quiz":
            rows.append([btn("📥 Импорт вопросов от ИИ", f"a:ev:ei:{eid}")])
        if ev["private"]:
            rows.append([btn("📣 Опубликовать в чате", f"pp:{eid}")])
        else:
            rows.append([btn("🚀 Запустить (разослать созыв)", f"a:ev:go:{eid}")])
        rows.append([btn("✏️ Редактировать", f"a:ev:ed:{eid}"), btn("Удалить", f"a:ev:del:{eid}", "trash", "danger")])
    elif st == "registration":
        if not ev["private"]:
            rows += [[btn("📣 Доп. созыв", f"a:ev:re:{eid}")], [btn("▶️ Начать сейчас", f"a:ev:now:{eid}")]]
        rows += [[btn("⛔ Отменить", f"a:ev:stop:{eid}")]]
    elif st == "running":
        rows += [[btn("⛔ Остановить", f"a:ev:stop:{eid}")]]
    else:
        rows += [[btn("Удалить", f"a:ev:del:{eid}", "trash", "danger")]]
    rows.append([btn("🔄 Обновить", f"a:ev:o:{eid}")])
    rows.append(back_row("a:ev:p:0"))
    return NL.join(L), kb(*rows)


async def show_event(aid, eid):
    t, m = ev_card(eid)
    await edit_panel(aid, t, m)


async def admin_event_cb(aid, p):
    op = p[2] if len(p) > 2 else None
    if op == "p":  # список с листанием
        page = int(p[3]) if len(p) > 3 else 0
        ASTATE.pop(aid, None)
        total = one("SELECT COUNT(*) c FROM events")["c"]
        pages = max(1, (total + PAGE - 1) // PAGE)
        page = max(0, min(page, pages - 1))
        rows = allr("SELECT * FROM events ORDER BY id DESC LIMIT ? OFFSET ?", PAGE, page * PAGE)
        btns = [[btn(f"#{x['id']} {json.loads(x['cfg']).get('title', '')[:20]} · {STATUS_RU.get(x['status'])}",
                     f"a:ev:o:{x['id']}")] for x in rows]
        nav = []
        if page > 0:
            nav.append(btn("◀️ Назад", f"a:ev:p:{page - 1}"))
        nav.append(btn(f"{page + 1}/{pages}", f"a:ev:p:{page}"))
        if page < pages - 1:
            nav.append(btn("Вперёд ▶️", f"a:ev:p:{page + 1}"))
        await edit_panel(aid, f"📋 <b>События</b> (всего {total})", kb(*btns, nav, back_row("a:home")))
        return
    if op == "new":
        t = p[3]
        ASTATE[aid] = dict(kind="wiz", etype=t, eid=None, i=0, cfg={}, single=None, qstage=None, chat=None)
        await wiz_show(aid)
        return
    eid = int(p[3])
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        await edit_panel(aid, "Событие не найдено.", kb(back_row("a:ev:p:0")))
        return
    if op == "o":
        await show_event(aid, eid)
    elif op == "del":
        if ev["status"] in ("registration", "running"):
            await edit_panel(aid, "Сначала остановите событие.", kb(back_row("a:ev:p:0")))
            return
        q("DELETE FROM events WHERE id=?", eid)
        q("DELETE FROM ev_players WHERE event_id=?", eid)
        q("DELETE FROM ev_msgs WHERE event_id=?", eid)
        await edit_panel(aid, "🗑 Событие удалено.", kb(back_row("a:ev:p:0")))
    elif op == "go":
        res = await launch_event(eid)
        if res:
            await edit_panel(aid, res, kb(back_row("a:ev:p:0")))
        else:
            await show_event(aid, eid)
    elif op == "re":
        if ev["status"] == "registration" and not ev["private"]:
            asyncio.create_task(announce_public(eid, True))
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
        rows = [[btn(f"{LAB[s['k']]}: {c.get(s['k'])}"[:60], f"a:ev:ef:{eid}:{s['k']}")] for s in STEPS[ev["type"]]]
        if ev["type"] == "quiz":
            rows.append([btn("❓ Пересоздать вопросы", f"a:ev:eq:{eid}")])
        rows.append(back_row(f"a:ev:o:{eid}"))
        await edit_panel(aid, "✏️ Что изменить?", kb(*rows))
    elif op == "ef":
        key = p[4]
        c = json.loads(ev["cfg"])
        steps = [s for s in STEPS[ev["type"]] if s["k"] == key]
        ASTATE[aid] = dict(kind="wiz", etype=ev["type"], eid=eid, i=0, cfg=c, single=key, steps=steps,
                           qstage=None, chat=None)
        await wiz_show(aid)
    elif op == "ei":
        if ev["status"] != "draft" or ev["type"] != "quiz":
            await edit_panel(aid, "Импорт доступен только для черновика викторины.", kb(back_row(f"a:ev:o:{eid}")))
            return
        c = json.loads(ev["cfg"])
        c.setdefault("questions", [])
        ASTATE[aid] = dict(kind="wiz", etype="quiz", eid=eid, i=0, cfg=c, single="questions", qstage="imp", chat=None)
        await wiz_show(aid)
    elif op == "eq":
        c = json.loads(ev["cfg"])
        c["questions"] = []
        ASTATE[aid] = dict(kind="wiz", etype="quiz", eid=eid, i=0, cfg=c, single="questions", qstage="q", chat=None)
        await wiz_show(aid)


async def start_private_wizard(uid, etype, chat_id, msg_ref):
    if msg_ref:
        PANEL[uid] = msg_ref
    else:
        s = await send(uid, "⏳")
        if not s:
            return
        PANEL[uid] = (s.chat.id, s.message_id)
    ASTATE[uid] = dict(kind="wiz", etype=etype, eid=None, i=0, cfg={}, single=None, qstage=None, chat=chat_id)
    await wiz_show(uid)


async def wiz_show(aid):
    st = ASTATE[aid]
    st.setdefault("steps", STEPS[st["etype"]])
    if st.get("qstage"):
        return await qwiz_show(aid)
    step = st["steps"][st["i"]]
    total = len(st["steps"])
    head = f"📝 <b>{GAME_NAME[st['etype']]}</b> — шаг {st['i'] + 1}/{total}"
    rows = []
    if step["t"] == "int":
        rows.append([btn(f"По умолчанию: {step['d']}", "a:wz:def")])
    elif step["t"] == "opt":
        rows.append([btn("Пропустить", "a:wz:skip")])
    rows.append([btn("Отмена", "a:wz:cancel", "back")])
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
    c.setdefault("cond", "")
    if st["eid"]:
        q("UPDATE events SET cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), st["eid"])
        eid = st["eid"]
    else:
        chat_id = st.get("chat") or 0
        eid = q("INSERT INTO events(type,status,cfg,created,chat_id,private) VALUES(?,?,?,?,?,?)",
                st["etype"], "draft", json.dumps(c, ensure_ascii=False), time.time(),
                chat_id, 1 if chat_id else 0).lastrowid
    ASTATE.pop(aid, None)
    if one("SELECT private FROM events WHERE id=?", eid)["private"] and aid not in ADMINS:
        t, mk = ev_card(eid)
        await edit_panel(aid, f"{ce('check')} Игра сохранена.\n\n{t}\n\nОпубликуйте её в чате, там же будет старт.",
                         kb([btn("📣 Опубликовать в чате", f"pp:{eid}")], back_row("m:main")))
    else:
        await show_event(aid, eid)


MAX_Q = 20
AI_PROMPT = (
    "Составь викторину на тему: [ТЕМА]. Количество вопросов: [N] (не больше 20). "
    "У каждого вопроса от 2 до 10 вариантов ответа и ровно один верный. Верный вариант ставь в случайное место, "
    "не всегда первым. Вопрос — до 300 символов, вариант — до 80. "
    "Выведи ТОЛЬКО список в точном формате ниже, без вступления, пояснений, markdown и нумерации вопросов. "
    "Блоки разделяй пустой строкой.\n\n"
    "Вопрос: текст вопроса\n- вариант 1\n- вариант 2\n- вариант 3\nПравильный: номер верного варианта (число)")


def parse_quiz(txt, room):
    out = []
    for i, block in enumerate([b for b in re.split(r"\n\s*\n", txt.strip()) if b.strip()], 1):
        qt, ans, c = None, [], None
        for line in block.split(NL):
            ln = line.strip()
            low = ln.lower()
            if low.startswith("вопрос:"):
                qt = ln[7:].strip()
            elif ln.startswith(("-", "•", "—")):
                ans.append(ln[1:].strip())
            elif low.startswith("правильный:"):
                d = "".join(ch for ch in ln[11:] if ch.isdigit())
                c = int(d) if d else None
        if not qt or len(qt) > 300:
            return None, f"Блок {i}: нет вопроса или он длиннее 300 символов."
        if not (2 <= len(ans) <= 10) or any(not a or len(a) > 80 for a in ans):
            return None, f"Блок {i}: нужно от 2 до 10 вариантов (каждый до 80 символов)."
        if c is None or not (1 <= c <= len(ans)):
            return None, f"Блок {i}: неверно указан номер правильного ответа."
        out.append({"q": qt, "a": ans, "c": c - 1})
    if not out:
        return None, "Не нашла ни одного вопроса."
    return out[:room], None


async def qwiz_show(aid):
    st = ASTATE[aid]
    qs = st["cfg"].setdefault("questions", [])
    stage = st["qstage"]
    cancel = [btn("Отмена", "a:wz:cancel", "back")]
    err = st.pop("err", None)
    es = f"\n\n⚠️ {err}" if err else ""
    n = len(qs) + 1
    if stage == "q":
        hint = ""
        if not qs or st.get("showprompt"):
            hint = (f"\n\n🤖 <b>Промпт для ИИ</b>. Подставьте тему и число вопросов, "
                    f"ответ ИИ целиком отправьте мне:\n<code>{h(AI_PROMPT)}</code>")
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b> (всего до {MAX_Q})\n\nОтправьте текст одного вопроса (до 300 символов) "
                              f"<b>или сразу список вопросов</b> в формате ниже.{hint}{es}",
                         kb([btn("📥 Импорт вопросов от ИИ", "a:wz:imp")], [btn("🤖 Промпт для ИИ", "a:wz:prompt")], cancel))
    elif stage == "imp":
        await edit_panel(aid, f"📥 <b>Импорт вопросов от ИИ</b> (сейчас: {len(qs)}, ещё можно: {MAX_Q - len(qs)})\n\n"
                              f"Ответ ИИ отправьте мне <b>текстом</b> или файлом <b>.txt</b>.\n\n"
                              f"<code>{h(AI_PROMPT)}</code>{es}",
                         kb([btn("К ручному вводу", "a:wz:q")], cancel))
    elif stage == "a":
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b>\n\nОтправьте варианты ответов — каждый с новой строки (от 2 до 10).{es}", kb(cancel))
    elif stage == "c":
        k = len(st["tmp"]["a"])
        nums = [btn(str(j), f"a:wz:c:{j}") for j in range(1, k + 1)]
        rows = [nums[i:i + 5] for i in range(0, len(nums), 5)]
        await edit_panel(aid, f"❓ <b>Вопрос {n}</b>\n\nКакой вариант правильный? Нажмите номер.{es}", kb(*rows, cancel))
    elif stage == "more":
        row = [btn("✅ Готово", "a:wz:done")]
        if len(qs) < MAX_Q:
            row.insert(0, btn("➕ Ещё вопрос", "a:wz:more"))
        await edit_panel(aid, f"✅ Добавлено. Всего вопросов: {len(qs)} из {MAX_Q}.",
                         kb(row, [btn("📥 Импорт от ИИ", "a:wz:imp")], cancel))


async def wiz_cb(aid, p):
    st = ASTATE.get(aid)
    if not st or st.get("kind") != "wiz":
        return
    op = p[2]
    if op == "cancel":
        ASTATE.pop(aid, None)
        if st.get("chat") and aid not in ADMINS:
            return await edit_panel(aid, f"{ce('info')} Настройка отменена. Нажмите /start, чтобы открыть меню.")
        return await edit_panel(aid, "Отменено.", kb(back_row("a:home")))
    if st.get("qstage"):
        if op == "c":
            j = int(p[3])
            st["tmp"]["c"] = j - 1
            st["cfg"]["questions"].append(st.pop("tmp"))
            st["qstage"] = "more"
        elif op == "imp":
            st["qstage"] = "imp"
        elif op == "q":
            st["qstage"] = "q"
        elif op == "prompt":
            st["showprompt"] = not st.get("showprompt")
        elif op == "more":
            st["qstage"] = "q"
        elif op == "done":
            st["qstage"] = None
            return await wiz_finish(aid)
        return await qwiz_show(aid)
    step = st["steps"][st["i"]]
    if op == "def":
        return await wiz_set(aid, step["d"])
    if op == "skip":
        return await wiz_set(aid, "")


async def wiz_text(aid, txt):
    st = ASTATE[aid]
    if st.get("qstage"):
        stage = st["qstage"]
        if stage in ("q", "imp") and "правильный:" in txt.lower() and "вопрос:" in txt.lower():
            room = MAX_Q - len(st["cfg"]["questions"])
            lst, err = parse_quiz(txt, room)
            if err:
                st["err"] = err
            else:
                st["cfg"]["questions"].extend(lst)
                st["qstage"] = "more"
        elif stage == "imp":
            st["err"] = "Не вижу вопросов в нужном формате (строки «Вопрос:», «- вариант», «Правильный:»)."
        elif stage == "q":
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
    if not txt and step["t"] == "text":
        st["err"] = "Текст не может быть пустым."
        return await wiz_show(aid)
    await wiz_set(aid, txt[:300])


async def admin_input(m: Message):
    aid = m.from_user.id
    st = ASTATE[aid]
    k = st["kind"]
    if k == "img":
        if not m.photo:
            await safe(m.delete)
            return await edit_panel(aid, "❌ Нужно отправить фото (не файлом).", kb([btn("Отмена", "a:img", "back")]))
        key = st["key"]
        f = await bot.get_file(m.photo[-1].file_id)
        raw = (await bot.download_file(f.file_path)).read()
        set_media(key, raw, f"{key}.jpg")
        PHOTO_ID.pop(key, None)
        ASTATE.pop(aid, None)
        await safe(m.delete)
        return await edit_panel(aid, f"✅ Картинка для «{SCREEN_NAMES[key]}» сохранена.", kb(back_row("a:img")))
    txt = (m.text or "").strip()
    if k == "wiz" and st.get("qstage") == "imp" and m.document:
        try:
            f = await bot.get_file(m.document.file_id)
            txt = (await bot.download_file(f.file_path)).read().decode("utf-8-sig").strip()
        except Exception:
            txt = ""
    if k == "wiz":
        await safe(m.delete)
        return await wiz_text(aid, txt)
    if k == "season_name":
        await safe(m.delete)
        name = (m.html_text or "").strip()[:200]
        if not name:
            return await edit_panel(aid, "Название не может быть пустым.", kb([btn("Отмена", "a:se", "back")]))
        now = time.time()
        q("INSERT INTO seasons(name,start,end,status) VALUES(?,?,?,?)", name, now,
          now + st["days"] * 86400, "active")
        ASTATE.pop(aid, None)
        return await edit_panel(aid, f"🏁 Сезон создан: {name}", kb(back_row("a:se")))
    if k == "bc":
        # черновик сохраняем с премиум-эмодзи: текст с сущностями или ссылка на медиа
        if m.text:
            BC[aid] = dict(text=m.html_text, aud="all")
        else:
            BC[aid] = dict(text=None, chat=m.chat.id, mid=m.message_id, aud="all")
        ASTATE.pop(aid, None)
        has_ev = one("SELECT 1 FROM events WHERE status IN ('registration','running')")
        rows = [[btn("📢 Всем пользователям", "a:bca:all")]]
        if has_ev:
            rows.append([btn("🎯 Не участвующим в текущем событии", "a:bca:not")])
        rows.append([btn("Отмена", "a:home", "back")])
        return await edit_panel(aid, "📢 Кому отправить рассылку?", kb(*rows))
    if k == "import":
        if not m.document:
            await safe(m.delete)
            return
        try:
            f = await bot.get_file(m.document.file_id)
            raw = (await bot.download_file(f.file_path)).read()
            fname = (m.document.file_name or "").lower()
            n = import_zip(raw) if fname.endswith(".zip") else import_db(raw)
            ASTATE.pop(aid, None)
            await edit_panel(aid, f"✅ Импорт завершён. Пользователей в файле: {n}.", kb(back_row("a:home")))
        except Exception as e:
            await edit_panel(aid, f"❌ Не удалось импортировать: {h(e)}", kb(back_row("a:home")))
        await safe(m.delete)
        return
    if k == "dm_m":
        if m.text:
            c = await safe(bot.send_message, st["t"], m.html_text, parse_mode=ParseMode.HTML, _uid=st["t"])
        else:
            c = await safe(bot.copy_message, st["t"], m.chat.id, m.message_id, _uid=st["t"])
        ASTATE.pop(aid, None)
        await safe(m.delete)
        await edit_panel(aid, "✅ Сообщение отправлено." if c else "❌ Не удалось отправить.", kb(back_row("a:home")))
        return
    await safe(m.delete)
    if k in ("dm_t", "us_t"):
        t = resolve(txt)
        if t is None:
            await ask(aid, k, "❌ Пользователь не найден. Отправьте @юзернейм или числовой ID.")
            return
        if k == "us_t":
            ASTATE.pop(aid, None)
            await show_card(aid, t)
        else:
            await ask(aid, "dm_m", f"✉️ Получатель: {uname(U(t))}. Отправьте сообщение (любого типа).", t=t)


# ───────────────────────────── запуск и объявления ─────────────────────────────
def conds_text(c):
    parts = []
    if c["min_level"] > 1:
        parts.append(f"уровень не ниже {c['min_level']}")
    if c["max_players"]:
        parts.append(f"максимум участников — {c['max_players']}")
    if c.get("cond"):
        parts.append(h(c["cond"]))
    return "; ".join(parts) if parts else "без ограничений"


def ann_text(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    tail = f"Уже участников: {ce('user')} {cnt}"
    where = " в этом чате" if ev["private"] else ""
    if ev["type"] == "quiz":
        return (f"{ce('quiz')} <b>Созыв на викторину{where}!</b>\n\n"
                f"Чтобы принять участие, нажмите кнопку. Нужен игровой ник.\n\n"
                f"{ce('info')} Условия: {conds_text(c)}\n\n{tail}")
    return (f"{ce('dkey')} <b>Созыв на «Бесконечные двери»{where}!</b>\n\n"
            f"Чтобы принять участие, нажмите кнопку. Нужен игровой ник.\n\n"
            f"{ce('info')} Условия: {conds_text(c)}\n\n{tail}")


def fwd_row(eid):
    return [InlineKeyboardButton(text="🔁 Переслать", switch_inline_query=f"ev_{eid}")]


def join_kb(eid):
    return kb([btn("Участвовать", f"ev:j:{eid}", "up", "success")], fwd_row(eid))


def group_kb(eid):
    return kb([btn("Участвовать", f"ev:j:{eid}", "up", "success")],
              [btn("▶️ Начать сейчас", f"ev:go:{eid}", None, "primary")],
              fwd_row(eid))


def busy_check(private, chat_id, eid=None):
    if not private:
        if one("SELECT 1 FROM events WHERE status IN ('registration','running') AND private=0 AND id!=?", eid or 0):
            return "Уже идёт публичная игра — сначала завершите её."
    else:
        if one("SELECT 1 FROM events WHERE status IN ('registration','running') AND private=1 AND chat_id=? AND id!=?",
               chat_id, eid or 0):
            return "В этом чате уже идёт другая игра."
    return None


async def launch_event(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "draft":
        return "Игра уже запущена или не найдена."
    err = busy_check(bool(ev["private"]), ev["chat_id"], eid)
    if err:
        return err
    c = json.loads(ev["cfg"])
    c["start_at"] = time.time() + c["wait_min"] * 60 if c.get("wait_min") else None
    q("UPDATE events SET status='registration', cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), eid)
    q("DELETE FROM ev_players WHERE event_id=?", eid)
    if ev["private"]:
        await announce_private(eid)
    else:
        q("DELETE FROM ev_msgs WHERE event_id=?", eid)
        ANN_COUNT[eid] = 0
        asyncio.create_task(announce_public(eid))
    return None


PHOTO_ID = {}  # ключ картинки -> file_id (кэш после первой отправки)
SCREEN_NAMES = {"menu": "Главное меню", "games": "Игры", "leaders": "Лидеры", "level": "Уровень",
                "nick": "Игровой ник", "priv": "Приватная игра", "quiz": "Созыв на викторину",
                "doors": "Созыв на двери"}


def media_row(key):
    return one("SELECT data, filename FROM media WHERE key=?", key)


def set_media(key, data, filename):
    q("INSERT OR REPLACE INTO media(key,data,filename) VALUES(?,?,?)", key, data, filename)


def photo_src(key):
    """None — картинки нет. Своя из БД, иначе стандартная (если есть)."""
    if not key:
        return None
    if key in PHOTO_ID:
        return PHOTO_ID[key]
    row = media_row(key)
    if row:
        if row["data"] is None:
            return None
        return BufferedInputFile(bytes(row["data"]), filename=row["filename"] or f"{key}.jpg")
    if key in PHOTO:
        return URLInputFile(PHOTO[key], filename=f"{key}.png", timeout=60)
    return None


def remember_photo(key, m):
    if m is not None and getattr(m, "photo", None):
        PHOTO_ID.setdefault(key, m.photo[-1].file_id)


async def send_screen(chat_id, key, text, markup=None):
    """Экран: картинка, если задана, иначе текст."""
    img = photo_src(key)
    if img is None:
        return await send(chat_id, text, markup)
    m = await safe(bot.send_photo, chat_id, img, caption=text, reply_markup=markup, _uid=chat_id)
    if m is None:
        return await send(chat_id, text, markup)
    remember_photo(key, m)
    return m


def ann_key(eid):
    ev = one("SELECT type FROM events WHERE id=?", eid)
    return "quiz" if ev["type"] == "quiz" else "doors"


def ann_photo(eid):
    return PHOTO[ann_key(eid)]  # для инлайн-пересылки нужна публичная ссылка


async def send_ann_pm(uid, eid, markup=None):
    return await send_screen(uid, ann_key(eid), ann_text(eid), markup)


async def send_ann_chat(chat_id, eid, markup=None):
    return await send_screen(chat_id, ann_key(eid), ann_text(eid), markup)


async def announce_private(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    m = await send_ann_chat(ev["chat_id"], eid, group_kb(eid))
    if m:
        c["amid"] = m.message_id
        q("UPDATE events SET cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), eid)


async def update_group_ann(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    if not c.get("amid"):
        return
    await safe(bot.edit_message_caption, caption=ann_text(eid), chat_id=ev["chat_id"], message_id=c["amid"],
               reply_markup=group_kb(eid))


async def close_group_ann(eid, note):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    if not c.get("amid"):
        return
    await safe(bot.edit_message_caption, caption=ann_text(eid) + f"\n\n{note}", chat_id=ev["chat_id"],
               message_id=c["amid"], reply_markup=None)


async def announce_public(eid, only_new=False):
    if only_new:
        ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0 AND id NOT IN "
                                     "(SELECT user_id FROM ev_players WHERE event_id=?)", eid)]
    else:
        ids = [x["id"] for x in allr("SELECT id FROM users WHERE active=1 AND banned=0")]
    for i in range(0, len(ids), 30):
        res = await asyncio.gather(*[send_ann_pm(u, eid, join_kb(eid)) for u in ids[i:i + 30]], return_exceptions=True)
        for u, mm in zip(ids[i:i + 30], res):
            if mm and not isinstance(mm, Exception):
                q("INSERT INTO ev_msgs VALUES(?,?,?)", eid, u, mm.message_id)


async def update_ann(eid):
    text = ann_text(eid)
    rows = allr("SELECT user_id,msg_id FROM ev_msgs WHERE event_id=?", eid)
    for i in range(0, len(rows), 30):
        await asyncio.gather(*[safe(bot.edit_message_caption, caption=text, chat_id=x["user_id"],
                                    message_id=x["msg_id"], reply_markup=join_kb(eid), _uid=x["user_id"])
                               for x in rows[i:i + 30]], return_exceptions=True)


async def close_ann(eid, note):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return
    if ev["private"]:
        return await close_group_ann(eid, note)
    text = ann_text(eid) + f"\n\n{note}"
    rows = allr("SELECT user_id,msg_id FROM ev_msgs WHERE event_id=?", eid)
    for i in range(0, len(rows), 30):
        await asyncio.gather(*[safe(bot.edit_message_caption, caption=text, chat_id=x["user_id"],
                                    message_id=x["msg_id"], _uid=x["user_id"])
                               for x in rows[i:i + 30]], return_exceptions=True)


@r.callback_query(F.data.startswith("ev:j:"))
async def ev_join(cb: CallbackQuery):
    eid, uid = int(cb.data.split(":")[2]), cb.from_user.id
    touch(cb.from_user)
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "registration":
        return await cb.answer("Регистрация уже закрыта", show_alert=True)
    c = json.loads(ev["cfg"])
    row = U(uid)
    if row["banned"]:
        return await cb.answer("Вы заблокированы в боте", show_alert=True)
    if level_of(row["gwins"]) < c["min_level"]:
        return await cb.answer(f"Нужен уровень не ниже {c['min_level']}", show_alert=True)
    if not row["nick"]:
        return await cb.answer("Нужен игровой ник: откройте личку бота → Главное меню → Игровой ник", show_alert=True)
    if one("SELECT 1 FROM ev_players WHERE event_id=? AND user_id=?", eid, uid):
        return await cb.answer("Вы уже участвуете ✅", show_alert=True)
    if player_game(uid):
        return await cb.answer("Вы уже участвуете в другой игре", show_alert=True)
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    if c["max_players"] and cnt >= c["max_players"]:
        return await cb.answer("Все места заняты", show_alert=True)
    if ev["private"]:
        ok = await send(uid, f"{ce('check')} Вы записаны в игру «{h(c['title'])}». Ждите старта в чате.")
        if not ok:
            return await cb.answer("Сначала откройте личку бота и нажмите /start", show_alert=True)
    q("INSERT INTO ev_players(event_id,user_id) VALUES(?,?)", eid, uid)
    await cb.answer("✅ Вы участвуете!", show_alert=True)
    if ev["private"]:
        await update_group_ann(eid)
    else:
        asyncio.create_task(update_ann(eid))
    if c["max_players"] and cnt + 1 >= c["max_players"]:
        asyncio.create_task(delayed_start(eid))


async def delayed_start(eid):
    await asyncio.sleep(2)
    await start_event(eid)


@r.callback_query(F.data.startswith("ev:go:"))
async def ev_go(cb: CallbackQuery):
    eid = int(cb.data.split(":")[2])
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or not ev["private"] or ev["status"] != "registration":
        return await cb.answer("Игра уже не в регистрации", show_alert=True)
    if not await is_chat_admin(ev["chat_id"], cb.from_user.id):
        return await cb.answer("Начать может администратор чата", show_alert=True)
    await cb.answer()
    res = await start_event(eid, manual=True)
    if res:
        await send_chat(ev["chat_id"], f"{ce('info')} {res}")


async def start_event(eid, auto=False, manual=False):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "registration":
        return "Регистрация уже закрыта."
    if busy_check(bool(ev["private"]), ev["chat_id"], eid):
        return "Сейчас уже идёт другая игра."
    c = json.loads(ev["cfg"])
    ids = [x["user_id"] for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", eid)]
    need = 1 if ev["type"] == "quiz" else 2
    if len(ids) < need:
        if auto:
            wait = max(5, int(c.get("wait_min") or 5))
            c["start_at"] = time.time() + wait * 60
            q("UPDATE events SET cfg=? WHERE id=?", json.dumps(c, ensure_ascii=False), eid)
            msg = f"ℹ️ Участников меньше {need}, старт перенесён на {wait} мин."
            if ev["private"]:
                await send_chat(ev["chat_id"], msg)
            else:
                await notify_admins(f"ℹ️ Событие #{eid}: {msg}")
            return None
        return f"Нужно минимум {need} участн."
    q("UPDATE events SET status='running' WHERE id=?", eid)
    players = {}
    for u in ids:
        row = U(u)
        players[u] = newp(row["nick"] or "Игрок", uname(row))
    g = dict(type=ev["type"], eid=eid, cfg=c, players=players, chat=ev["chat_id"],
             private=bool(ev["private"]), task=None, phase="", logs={}, winner=None, turn=0)
    GAMES[eid] = g
    asyncio.create_task(close_ann(eid, f"{ce('info')} Регистрация закрыта."))
    runner = run_quiz if ev["type"] == "quiz" else run_doors
    g["task"] = asyncio.create_task(run_wrapper(runner, g, eid))
    return None


async def run_wrapper(runner, g, eid):
    """При ошибке игра продолжается с того же места. Аварийно останавливается только после 20 сбоев подряд."""
    attempts = 0
    try:
        while True:
            try:
                await runner(g)
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                attempts += 1
                log.exception("Ошибка в игре #%s (попытка %s)", eid, attempts)
                await notify_admins(f"⚠️ В игре #{eid} произошла ошибка (попытка {attempts}). Игра продолжается, см. логи.")
                if attempts >= 20:
                    q("UPDATE events SET status='aborted' WHERE id=?", eid)
                    return
                await asyncio.sleep(2)
    finally:
        GAMES.pop(eid, None)


async def stop_event(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    if not ev:
        return
    ids = [x["user_id"] for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", eid)]
    if ev["status"] == "registration":
        q("UPDATE events SET status='cancelled' WHERE id=?", eid)
        asyncio.create_task(close_ann(eid, f"{ce('info')} Игра отменена."))
    elif ev["status"] == "running":
        g = GAMES.get(eid)
        if g and g["task"]:
            g["task"].cancel()
        GAMES.pop(eid, None)
        q("UPDATE events SET status='cancelled' WHERE id=?", eid)
        for u in ids:
            await send(u, f"{ce('info')} Игра остановлена администрацией. Нажмите /start")


async def bcast(g, text, markup=None):
    await asyncio.gather(*[send(u, text, markup) for u in g["players"] if g["players"][u]["alive"]],
                         return_exceptions=True)


async def publish_result(g, text):
    """Итоги публикуются в чат, где играли (приватные) или админам (публичные)."""
    if g["private"] and g["chat"]:
        await send_chat(g["chat"], text)
    else:
        await notify_admins(text)


def add_win(uid, gtype, public):
    q("UPDATE users SET gwins=gwins+1 WHERE id=?", uid)
    if public:
        col = WIN_COL[gtype]
        q(f"UPDATE users SET {col}={col}+1 WHERE id=?", uid)


async def confirm_winner(g, w):
    eid = g["eid"]
    if g["private"]:
        return
    m = await send(w, f"{ce('win')} Ты выжил! Нажми кнопку, чтобы подтвердить, что ты онлайн. Она действует 10 минут.",
                   kb([btn("Подтвердить", f"ev:ok:{eid}", "check", "success")]))
    WIN[w] = (eid, time.time() + 600)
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


def invite_text(eid):
    ev = one("SELECT * FROM events WHERE id=?", eid)
    c = json.loads(ev["cfg"])
    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", eid)["c"]
    if ev["type"] == "quiz":
        head = f"{ce('quiz')} Приглашение: Викторина"
    else:
        head = f"{ce('key')} Приглашение: Бесконечные двери"
    return (f"{head}\n\n"
            f"{ce('info')} Условия: {conds_text(c)}\n"
            f"{ce('user')} Участников: {cnt}\n\n"
            f"Нажмите «Участвовать», чтобы попасть в игру.")


@r.inline_query(F.query.startswith("ev_"))
async def inline_invite(iq: InlineQuery):
    eid_s = iq.query[3:]
    if not eid_s.isdigit():
        return await iq.answer([], cache_time=1, is_personal=True)
    eid = int(eid_s)
    ev = one("SELECT status FROM events WHERE id=?", eid)
    if not ev or ev["status"] != "registration":
        return await iq.answer([], cache_time=1, is_personal=True)
    photo = ann_photo(eid)
    res = InlineQueryResultPhoto(
        id=f"inv{eid}",
        photo_url=photo,
        thumbnail_url=photo,
        title="Пригласить в игру",
        description="Отправить приглашение с кнопкой «Участвовать»",
        caption=invite_text(eid),
        parse_mode=ParseMode.HTML,
        reply_markup=kb([InlineKeyboardButton(text="Участвовать", url=f"https://t.me/{BOT_USERNAME}?start=ev_{eid}")]))
    await iq.answer([res], cache_time=1, is_personal=True)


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


async def run_quiz(g):
    P, c, eid = g["players"], g["cfg"], g["eid"]
    Q = c["questions"]
    T = c["qtime"]
    intro = (f"{ce('quiz')} <b>Викторина начинается!</b> Вопросов: {len(Q)}. "
             f"Чем быстрее верный ответ, тем больше очков.")
    if not g.get("started"):
        g["started"] = True
        await asyncio.gather(*[send(u, intro) for u in P], return_exceptions=True)
        await asyncio.sleep(4)
    for qi, qq in enumerate(Q):
        if qi < g.get("next_q", 0):
            continue
        g["next_q"] = qi + 1
        for p in P.values():
            p["ans"] = None
            p["pts"] = 0
            p["last"] = None
        g.update(q=qi, active=True, t0=time.time(), deadline=time.time() + T)
        markup = quiz_kb(eid, qi, len(qq["a"]))
        first = quiz_text(qq, qi, T)

        async def first_send(u):
            m = await send(u, first, markup)
            P[u]["mid"] = m.message_id if m else None
            P[u]["last"] = first
        await asyncio.gather(*[first_send(u) for u in P], return_exceptions=True)
        g["t0"] = time.time()
        g["deadline"] = g["t0"] + T

        async def tick(u):
            p = P[u]
            if not p["mid"]:
                return
            txt = quiz_text(qq, qi, max(0, g["deadline"] - time.time()), p["ans"] is not None)
            if txt != p["last"]:
                p["last"] = txt
                await safe(bot.edit_message_text, text=txt, chat_id=u, message_id=p["mid"], reply_markup=markup, _uid=u)
        while time.time() < g["deadline"] and not all(p["ans"] is not None for p in P.values()):
            t_start = time.time()
            await asyncio.gather(*[tick(u) for u in P], return_exceptions=True)
            await asyncio.sleep(max(0.05, 1 - (time.time() - t_start)))
        g["active"] = False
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
    await finish_quiz(g)


async def finish_quiz(g):
    P, eid = g["players"], g["eid"]
    q("UPDATE events SET status='finished' WHERE id=?", eid)
    rank = sorted(P.items(), key=lambda kv_: -kv_[1]["score"])
    if rank and rank[0][1]["score"] > 0:
        add_win(rank[0][0], "quiz", not g["private"])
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
    adm = NL.join(f"{i + 1}. {h(p['name'])} — {p['score']}" for i, (_, p) in enumerate(rank[:5]))
    await publish_result(g, f"{ce('quiz')} <b>Викторина #{eid} завершена.</b>\n{adm}")


@r.callback_query(F.data.startswith("qz:"))
async def quiz_answer(cb: CallbackQuery):
    _, eid, qi, ans = cb.data.split(":")
    eid, qi, ans, uid = int(eid), int(qi), int(ans), cb.from_user.id
    g = GAMES.get(eid)
    if not g or g["type"] != "quiz" or uid not in g["players"]:
        await cb.answer("Вы не участвуете в этой викторине", show_alert=True)
        return
    if g.get("q") != qi or not g.get("active") or time.time() > g["deadline"]:
        await cb.answer("Время вышло", show_alert=True)
        return
    p = g["players"][uid]
    if p["ans"] is not None:
        await cb.answer("Ответ уже принят — изменить его нельзя", show_alert=True)
        return
    qq = g["cfg"]["questions"][qi]
    T = g["cfg"]["qtime"]
    el = max(0.0, time.time() - g["t0"])
    p["ans"] = ans
    if ans - 1 == qq["c"]:
        bonus = int(round(max(100, min(500, 500 - 400 * el / T))))
        p["pts"] = 1000 + bonus
        p["score"] += p["pts"]
    await cb.answer("Ответ принят ✅")


# ───────────────────────────── Бесконечные двери ─────────────────────────────
# Пустая комната 30%, остальное 70% распределено по событиям и предметам.
EMPTY_CHANCE = 30
DOOR_POOL = [("rat", 3), ("gas", 2), ("dark", 3), ("potion", 3), ("dbomb", 2), ("moon", 1),
             ("peacock", 2), ("seer", 2), ("gnome", 2), ("scroll", 1), ("vision", 2), ("titan", 1),
             ("dice", 3), ("demon", 3), ("death", 2), ("mines", 3), ("dmg2", 1), ("shield", 1),
             ("revenge", 1), ("armor_d", 1), ("khark", 1), ("poison", 1), ("flower", 3), ("gift", 2),
             ("pancake", 2), ("wand", 2), ("doll", 2), ("ring", 1), ("totem_im", 1), ("book", 1),
             ("cat", 1), ("pumpkin", 1), ("antidote", 1), ("vurd", 1), ("gunt", 1), ("varl", 1),
             ("kirt", 1), ("ist", 1), ("forc", 1), ("criz", 1), ("dert", 1), ("nameless", 1), ("totem_k", 1), ("kurh", 1), ("zuck", 1), ("joe", 1), ("murka", 1)]
GOLD_POOL = ["apple", "balm", "butterfly"]
KEY_CHANCE = 25          # шанс найти ключ в пустой комнате, %
ROOM_SHARED = {"rat", "dbomb"}
MASKS = ["🐶", "🐱", "🦊", "🐸", "🐼", "🐵", "🦁", "🐯", "🐨", "🐰", "🐮", "🐷"]


def roll_result(p, dtype, g=None):
    if dtype == "gold":
        if p["keys"] > 0:
            p["keys"] -= 1
            return "g_" + random.choice(GOLD_POOL)
        return None
    if p.get("dark"):  # Темнота: следующая дверь случайная, но предметы тоже не повторяются подряд
        p["dark"] = False
        cool = g.setdefault("cool", {}) if g is not None else {}
        cands = [k for k, _ in DOOR_POOL if cool.get(k, 0) == 0] + ["empty"]
        k = random.choice(cands)
        if k != "empty" and g is not None:
            cool[k] = random.choice([3, 4])
        return k
    if random.random() * 100 < EMPTY_CHANCE:
        return "empty"
    if p.get("kurh") and random.random() < 0.02:  # Курх: крысы чаще, но с тем же кулдауном
        if g is not None:
            g.setdefault("cool", {})["rat"] = random.choice([3, 4])
        return "rat"
    x = random.random() * 100
    if x < 0.01:
        return "instant"
    if x < 0.02:
        return "victory"
    if x < 0.1:
        return "rick"
    cool = g.setdefault("cool", {}) if g is not None else {}
    pool = [(k, w) for k, w in DOOR_POOL if cool.get(k, 0) == 0] or DOOR_POOL
    keys, w = zip(*pool)
    key = random.choices(keys, w)[0]
    if g is not None:  # один и тот же предмет не выпадает 2-3 хода подряд
        cool[key] = random.choice([3, 4])
    return key


def roll_doors(p):
    pg = 30 if p["dark"] else min(60, 10 + p["gold_bonus"])
    doors = ["gold" if random.random() * 100 < pg else "normal" for _ in range(p["doors_n"])]
    p["danger"] = None
    if p["vision"]:
        p["vision"] = False
        for i, d in enumerate(doors):
            if d == "gold" and p["keys"] == 0:
                p["danger"] = i
                break
    return doors


def make_rooms(alive):
    """10% шанс, что игрок окажется в комнате с другим игроком."""
    rooms = {u: [u] for u in alive}
    paired = set()
    order = list(alive)
    random.shuffle(order)
    for u in order:
        if u in paired or random.random() >= 0.10:
            continue
        others = [x for x in alive if x != u and x not in paired]
        if not others:
            continue
        x = random.choice(others)
        paired.update((u, x))
        rooms[u] = [u, x]
        rooms[x] = [u, x]
    return rooms


def log_add(g, u, text):
    g["logs"].setdefault(u, []).append(text)


def hearts(p):
    n = max(0, p["hp"])
    return ce("heart") * n + f" / {p['maxhp']}"


def bag_line(p):
    return " ".join(ce(k) for k in p["bag"]) if p["bag"] else "—"


def status_block(p):
    return (f"{hearts(p)}\n{ce('key')} - {p['keys']}\nУ вас: {bag_line(p)}")


def die(g, u):
    p = g["players"][u]
    if not p["alive"]:
        return
    if "totem_im" in p["bag"]:
        p["bag"].remove("totem_im")
        p["hp"] = 2
        log_add(g, u, f"{ce('totem_im')} Тотем бессмертия предотвратил смерть и вернул 2 сердца")
        return
    p["alive"] = False
    p["hp"] = 0
    log_add(g, u, f"{ce('cross')} Вы выбыли из игры. Возможно, вас кто-то возродит, не уходите!")
    for x, pp in g["players"].items():  # книга мертвых
        if pp["alive"] and "book" in pp["bag"]:
            pp["bag"].remove("book")
            item = random.choice(p["bag"]) if p["bag"] else random.choice(["pancake", "antidote"])
            if p["bag"]:
                p["bag"].remove(item)
            pp["bag"].append(item)
            log_add(g, x, f"{ce('book')} Книга мертвых принесла вам предмет из умершего игрока")
            break


def hurt(g, u, n):
    p = g["players"][u]
    if not p["alive"] or n <= 0 or p["shield"] > 0:
        return
    dmg = n * (2 if p["dmg2"] else 1)
    if p["armor"] or "ring" in p["bag"]:
        dmg = max(0, dmg - 1)
    p["hp"] -= dmg
    if p["hp"] <= 0:
        die(g, u)


def heal(g, u, n, cap=True):
    p = g["players"][u]
    if not p["alive"]:
        return
    if cap:
        p["hp"] = max(p["hp"], min(p["maxhp"], p["hp"] + n))
    else:
        p["hp"] += n


def kill_by(g, killer, victim):
    """Убийство игроком. Дерт и чёрная кошка защищают от игроков."""
    v = g["players"][victim]
    if not v["alive"]:
        return
    if killer != victim and (v["dert"] or "cat" in v["bag"]):
        log_add(g, killer, f"{ce('dert')} Цель защищена от игроков, удар не прошёл")
        return
    die(g, victim)
    k = g["players"][killer]
    if killer != victim and k["alive"] and "pumpkin" in k["bag"]:
        k["hp"] = k["maxhp"]
        log_add(g, killer, f"{ce('pumpkin')} Тотем тыква восстановил вам все сердца")


def turn_text(g, p, n, left):
    return (f"{ce('turn')} <b>Ход #{n}</b>\n\n"
            f"Выбери одну дверь под сообщением. Если ты не выберешь — потеряешь сердце.\n\n"
            f"Осталось: <b>{fmt_t(left)}</b>\n{status_block(p)}")


def door_kb(eid, p):
    row = []
    for i, d in enumerate(p["doors"]):
        icon = "gdoor" if d == "gold" else "door"
        label = "🔴" if p.get("danger") == i else "\u2800"
        row.append(btn(label, f"dr:{eid}:{i}", icon))
    return kb(row)


def use_kb(g, u):
    p = g["players"][u]
    eid = g["eid"]
    rows = []
    if "pancake" in p["bag"]:
        rows.append([btn("Съесть блинчик (необязательно)", f"use:{eid}:{u}:pancake", "pancake")])
    if "wand" in p["bag"]:
        rows.append([btn("Использовать палочку (необязательно)", f"use:{eid}:{u}:wand", "wand")])
    if p.get("doll_target") and g["players"].get(p["doll_target"], {}).get("x2"):
        rows.append([btn("Отменить куклу", f"use:{eid}:{u}:dollc", "doll")])
    if "book" in p["bag"]:
        rows.append([btn("Отказаться от книги", f"use:{eid}:{u}:bookno", "book")])
    return kb(*rows) if rows else None


async def run_doors(g):
    P, c, eid = g["players"], g["cfg"], g["eid"]
    T = max(5, min(25, int(c.get("round") or 15)))
    intro = (f"{ce('dkey')} <b>Бесконечные двери начались!</b>\n\n"
             f"Игроков: {ce('user')} {len(P)}. По умолчанию у каждого {ce('heart')} 3 сердца. "
             f"Выбирайте двери вовремя.")
    if not g.get("started"):
        g["started"] = True
        await bcast(g, intro)
        await asyncio.sleep(4)
    n = 0
    while True:
        alive = alive_ids(g)
        if len(alive) <= 1:
            break
        n += 1
        g["turn"] = n
        g["cool"] = {k: v - 1 for k, v in g.get("cool", {}).items() if v - 1 > 0}
        g["logs"] = {}
        g["phase"] = "choose"
        for u in alive:
            P[u]["pick"] = None
            P[u]["mg"] = None
            P[u]["doors"] = [] if P[u]["watch"] else roll_doors(P[u])
            if P[u]["watch"]:
                P[u]["pick"] = "watch"
        await asyncio.gather(*[door_send(g, u, n, T) for u in alive if P[u]["pick"] != "watch"],
                             return_exceptions=True)
        deadline = time.time() + T
        while time.time() < deadline:
            pending = [u for u in alive if P[u]["alive"] and P[u]["pick"] is None]
            if not pending:
                break
            await asyncio.sleep(min(3, max(0.1, deadline - time.time())))
            await asyncio.gather(*[door_tick(g, u, n) for u in pending], return_exceptions=True)
        g["phase"] = "resolve"
        rooms = make_rooms(alive)
        picked_items = {}
        evk = {}
        for u in alive:
            p = P[u]
            if not p["alive"]:
                continue
            if p["pick"] == "watch":
                p["watch"] = False
                log_add(g, u, f"{ce('seer')} Вы смотрели, как ходят другие игроки")
                continue
            if p["pick"] is None:
                log_add(g, u, f"{ce('heart')} Вы не выбрали дверь и потеряли сердце")
                hurt(g, u, 1)
                await edit_p(u, p["door_mid"], f"{ce('cross')} Вы не успели выбрать дверь.", None)
                continue
            key = roll_result(p, p["doors"][p["pick"]], g)
            await edit_p(u, p["door_mid"], f"{ce('check')} Вы открыли дверь. Результат ниже.", None)
            if key is None:
                continue
            if key in ("g_apple", "g_balm", "g_butterfly") or key not in ("empty", "instant", "victory"):
                picked_items[u] = key
            evk[u] = key
            apply_outcome(g, u, key, rooms, picked_items)
        for u in alive:
            if P[u]["alive"] and "totem_k" in P[u]["bag"]:
                for x in rooms.get(u, [u]):
                    if x != u and P[x]["alive"]:
                        hurt(g, x, 1)
                        log_add(g, x, f"{ce('totem_k')} Тотем убийц: вы были в одной комнате с {h(P[u]['name'])} — -1 сердце")
        g["phase"] = "room"
        for u in alive:
            p = P[u]
            lines = g["logs"].get(u) or [f"Пусто"]
            text = NL.join(lines) + "\n\n" + status_block(p)
            ek = evk.get(u)
            if ek and ek != "empty":
                await send(u, ce(ek[2:] if ek.startswith("g_") else ek))
            await send(u, text, use_kb(g, u) if p["alive"] else None)
        mg_players = [u for u in alive if P[u]["alive"] and P[u]["mg"]]
        await asyncio.gather(*[mg_send(g, u) for u in mg_players], return_exceptions=True)
        await asyncio.sleep(ROOM_T)
        for u in mg_players:
            if P[u]["mg"] and not P[u]["mg"].get("done"):
                await mg_default(g, u)
        for u in alive_ids(g):
            if P[u]["shield"] > 0:
                P[u]["shield"] -= 1
        if g.get("winner"):
            break
    await finish_doors(g)


async def door_send(g, u, n, T):
    p = g["players"][u]
    p["deadline"] = time.time() + T
    p["door_mid"] = None
    m = await send(u, turn_text(g, p, n, T), door_kb(g["eid"], p))
    if m:
        p["door_mid"] = m.message_id


async def door_tick(g, u, n):
    p = g["players"][u]
    left = p["deadline"] - time.time()
    if left <= 0 or p["pick"] is not None:
        return
    await edit_p(u, p["door_mid"], turn_text(g, p, n, left), door_kb(g["eid"], p))


@r.callback_query(F.data.startswith("dr:"))
async def door_cb(cb: CallbackQuery):
    parts = cb.data.split(":")
    if parts[1] == "x":
        return await door_exit(cb)
    eid, idx = int(parts[1]), int(parts[2])
    uid = cb.from_user.id
    g = GAMES.get(eid)
    if not g or g["type"] != "doors" or uid not in g["players"]:
        return await cb.answer("Игра не активна", show_alert=True)
    p = g["players"][uid]
    if not p["alive"] or p["pick"] is not None or g.get("phase") != "choose":
        return await cb.answer("Ход уже закрыт", show_alert=True)
    if idx >= len(p["doors"]):
        return await cb.answer()
    if p["doors"][idx] == "gold" and p["keys"] <= 0:
        await cb.answer("НЕТ КОЛЮЧА! ВЫБЕРИ ДРУГУЮ ДВЕРЬ ИЛИ ТЫ ПОТЕРЯЕШЬ СЕРДЦЕ", show_alert=True)
        return
    p["pick"] = idx
    await cb.answer("Дверь выбрана")
    await safe(cb.message.edit_text, f"{ce('check')} Вы выбрали дверь. Ждём остальных…", reply_markup=None)


async def door_exit(cb: CallbackQuery):
    uid = cb.from_user.id
    g = player_game(uid)
    if not g or g["type"] != "doors":
        return await cb.answer("Вы не в игре", show_alert=True)
    p = g["players"][uid]
    p["alive"] = False
    p["left"] = True
    await cb.answer("Вы вышли из игры")
    await safe(cb.message.edit_text, f"{ce('info')} Вы вышли из «Бесконечных дверей». Нажмите /start.", reply_markup=None)


def apply_outcome(g, u, key, rooms, picked_items):
    P = g["players"]
    p = P[u]
    alive = alive_ids(g)
    room = rooms.get(u, [u])
    nm = lambda x: h(P[x]["name"])
    # таинственная кукла: следующее событие у цели ×2
    m = 2 if (p["x2"] and key not in ("empty", "instant", "victory")) else 1
    if m == 2:
        p["x2"] = False

    if key.startswith("g_"):
        item = key[2:]
        if item == "apple":
            p["hp"] += 2
            log_add(g, u, f"{ce('apple')} Золотое яблоко: +2 сердца (может превысить максимум)")
        elif item == "balm":
            heal(g, u, 1)
            log_add(g, u, f"{ce('balm')} Бальзам: +1 сердце")
        else:
            others = [x for x in alive if x != u]
            if others:
                x = random.choice(others)
                p["hp"], P[x]["hp"] = P[x]["hp"], p["hp"]
                log_add(g, u, f"{ce('butterfly')} Кровавая бабочка: здоровье поменяно с {nm(x)}")
                log_add(g, x, f"{ce('butterfly')} Кровавая бабочка поменяла ваше здоровье")
            else:
                log_add(g, u, f"{ce('butterfly')} Кровавая бабочка никого не нашла")
        return

    if key == "empty":
        if random.random() * 100 < KEY_CHANCE:
            p["keys"] += 1
            log_add(g, u, "Похоже за дверью пусто… но вы нашли ключ")
        else:
            log_add(g, u, "Похоже за дверью пусто")
    elif key == "instant":
        log_add(g, u, f"{ce('instant')} Мгновенная смерть…")
        die(g, u)
    elif key == "victory":
        g["winner"] = u
        log_add(g, u, f"{ce('victory')} Это победа! Ты выйграл.")
    elif key == "rat":
        if "cat" in p["bag"] or "antidote" in p["bag"]:
            log_add(g, u, f"{ce('rat')} Мышь пыталась укусить, но вас защищает талисман")
        else:
            for x in room:
                k = 2 if p.get("kurh") else 1
                hurt(g, x, 1 * m * k)
                log_add(g, x, f"{ce('rat')} Крыса укусила: -{1 * m * k} сердце")
    elif key == "gas":
        for x in alive:
            hurt(g, x, 2 * m)
            log_add(g, x, f"{ce('gas')} Ядовитый газ: -{2 * m} сердца")
    elif key == "dbomb":
        for x in room:
            if "joe" in P[x]["bag"]:
                log_add(g, x, f"{ce('joe')} Кошка Джо защитила от взрыва")
                continue
            hurt(g, x, 2 * m)
            log_add(g, x, f"{ce('dbomb')} Комната обвалилась: -{2 * m} сердца")
    elif key == "moon":
        for x in alive:
            hurt(g, x, 1 * m)
            log_add(g, x, f"{ce('moon')} Кровавая луна: -{1 * m} сердце")
    elif key == "peacock":
        for x in alive:
            heal(g, x, 1 * m)
            log_add(g, x, f"{ce('peacock')} Великий павлин: +{1 * m} сердце")
    elif key == "dark":
        p["dark"] = True
        log_add(g, u, f"{ce('dark')} Темнота. Следующая дверь будет случайной")
    elif key == "khark":
        extra = 1 if random.random() < 0.5 else 0
        p["hp"] += (1 + extra) * m
        log_add(g, u, f"{ce('khark')} Зелье Кхарга: +{(1 + extra) * m} сердца (может превысить максимум)")
    elif key == "poison":
        target = u
        others = [x for x in alive if x != u]
        if others and random.random() < 0.5:
            target = random.choice(others)
        kill_by(g, u, target)
        log_add(g, u, f"{ce('poison')} Яд подействовал на {nm(target)}")
    elif key == "pancake":
        p["bag"].append("pancake")
        log_add(g, u, f"{ce('pancake')} Жирные блинчики. Есть их необязательно — восстановят всё здоровье, "
                      f"но потом вам будут попадаться только по 2 двери за ход")
    elif key == "flower":
        heal(g, u, 1 * m)
        log_add(g, u, f"{ce('flower')} Лечебный цветок: +{1 * m} сердце")
    elif key == "gift":
        p["gold_bonus"] = min(40, p["gold_bonus"] + 10)
        log_add(g, u, f"{ce('gift')} Дар: золотые двери будут встречаться чаще")
    elif key == "seer":
        p["watch"] = True
        cands = [x for x in alive if x != u and picked_items.get(x) and picked_items[x] != "seer"]
        if cands:
            x = random.choice(cands)
            log_add(g, u, f"{ce('seer')} Всевидящее око: вы получили находку {nm(x)}")
            apply_outcome(g, u, picked_items[x], rooms, {})
        else:
            log_add(g, u, f"{ce('seer')} Всевидящее око: в следующем ходу вы просто смотрите, как ходят другие")
    elif key == "gnome":
        if random.random() < 0.5:
            heal(g, u, 1 * m, cap=False)
            log_add(g, u, f"{ce('gnome')} Гном принял дар: бафф +{1 * m} сердце")
        else:
            hurt(g, u, 1 * m)
            log_add(g, u, f"{ce('gnome')} Гном принял дар: дебафф -{1 * m} сердце")
    elif key == "scroll":
        dead = [x for x in P if not P[x]["alive"] and not P[x]["left"]]
        if dead:
            x = random.choice(dead)
            P[x]["alive"] = True
            P[x]["hp"] = 1
            log_add(g, u, f"{ce('scroll')} Перо и пергамент воскресили {nm(x)}")
            log_add(g, x, f"{ce('scroll')} Вас воскресили! Вы снова в игре с 1 сердцем")
        else:
            log_add(g, u, f"{ce('scroll')} Перо и пергамент: воскрешать некого")
    elif key == "vision":
        p["vision"] = True
        log_add(g, u, f"{ce('vision')} Зелье видений: опасная дверь подсветится в следующем ходу")
    elif key == "titan":
        p["maxhp"] = max(p["maxhp"], 4)
        log_add(g, u, f"{ce('titan')} Здоровье титана: максимум сердец 4")
    elif key == "dice":
        p["mg"] = {"kind": "dice"}
    elif key == "demon":
        p["mg"] = {"kind": "demon", "code": "".join(random.choice("0123456789") for _ in range(3)), "buf": ""}
    elif key == "death":
        targets = random.sample(alive, min(3, len(alive)))
        for t in targets:
            P[t]["mask"] = random.choice(MASKS)
        p["mg"] = {"kind": "death", "targets": targets}
    elif key == "potion":
        p["mg"] = {"kind": "potion"}
    elif key == "dmg2":
        p["dmg2"] = True
        log_add(g, u, f"{ce('dmg2')} Получаемый урон ×2 до конца игры")
    elif key == "mines":
        p["mg"] = {"kind": "mines", "mine": random.randrange(9), "safe": 0, "opened": []}
    elif key == "shield":
        p["shield"] = 3
        log_add(g, u, f"{ce('shield')} Щит героев: 3 комнаты без урона")
    elif key == "revenge":
        victims = random.sample(alive, len(alive) // 2)
        for x in victims:
            die(g, x)
        log_add(g, u, f"{ce('revenge')} Месть Кхарга: выбыли {len(victims)} игроков")
    elif key == "armor_d":
        p["armor"] = True
        log_add(g, u, f"{ce('armor_d')} Урон уменьшен на 1 до конца игры")
    elif key == "murka":
        p["bag"].append("murka")
        p["doors_n"] = max(p["doors_n"], 6)
        log_add(g, u, f"{ce('murka')} Кошка Мурка: двери теперь до 6 за ход на всю игру")
    elif key in ("wand", "ring", "totem_im", "book", "antidote", "cat", "pumpkin", "joe", "totem_k"):
        p["bag"].append(key)
        note = {"wand": "Волшебная палочка. Использовать необязательно: заменит случайный предмет на самый слабый.",
                "ring": "Паучий перстень. Негативные события наносят на 1 урон меньше.",
                "totem_im": "Тотем бессмертия. Предотвратит следующую смерть и вернёт 2 сердца.",
                "book": "Книга мертвых. Получит предмет из первого умершего игрока. От книги можно отказаться.",
                "antidote": "Противоядие от мышей. Мышь не сможет вас убить весь игру.",
                "cat": "Чёрная кошка. Мыши и игроки не смогут вас убить.",
                "pumpkin": "Тотем тыква. При успешном убийстве врага восстанавливает все сердца.",
                "joe": "Кошка Джо. Защита от снарядов и взрывов на всю игру.",
                "totem_k": "Тотем убийц. Если окажетесь в одной комнате с игроком, он получит 1 урон. Действует всю игру."}[key]
        log_add(g, u, f"{ce(key)} {note}")
    elif key == "doll":
        others = [x for x in alive if x != u]
        if others:
            t = random.choice(others)
            P[t]["x2"] = True
            p["doll_target"] = t
            log_add(g, u, f"{ce('doll')} Таинственная кукла: у {nm(t)} следующее событие сработает ×2. Можно отменить")
        else:
            log_add(g, u, f"{ce('doll')} Таинственная кукла: соперников нет")
    elif key == "vurd":
        p["mg"] = {"kind": "guess", "secret": random.randint(1, 4), "penalty": 1, "name": "Вурдаал'г", "icon": "vurd"}
    elif key == "ist":
        p["mg"] = {"kind": "guess", "secret": random.randint(1, 4), "penalty": 1, "name": "Истребитель Миров"}
    elif key == "kurh":
        p["kurh"] = True
        log_add(g, u, f"{ce('kurh')} Курх: вы сильно боитесь крыс. Крысы попадаются на 2% чаще, их урон ×2")
    elif key == "zuck":
        p["mg"] = {"kind": "guess", "secret": random.randint(1, 9), "penalty": 1, "name": "Зуцк'х", "icon": "zuck", "max": 9}
    elif key == "rick":
        p["maxhp"] = 5
        heal(g, u, 99)
        log_add(g, u, f"{ce('rick')} Вы встретили Рика и Морти! Здоровье восстановлено и увеличено до 5. Как они тут оказались?")
    elif key == "gunt":
        p["mg"] = {"kind": "rps", "penalty": 2}
    elif key == "varl":
        heal(g, u, 99)
        p["maxhp"] = max(p["maxhp"], 4)
        log_add(g, u, f"{ce('varl')} Варлха Сияющая: полное восстановление и до 4 сердец")
    elif key == "kirt":
        hurt(g, u, 2 * m)
        log_add(g, u, f"{ce('kirt')} Киртхоцк Опустошитель: -{2 * m} сердца")
    elif key == "forc":
        heal(g, u, 99)
        p["maxhp"] = 5
        log_add(g, u, f"{ce('forc')} Форц'ха: полное восстановление и максимум 5 сердец")
    elif key == "criz":
        p["doors_n"] = 6 if "murka" in p["bag"] else 4
        log_add(g, u, f"{ce('criz')} Цриз: теперь вам попадаются по 4 двери за ход")
    elif key == "dert":
        p["dert"] = True
        log_add(g, u, f"{ce('dert')} Дерт: другие игроки не смогут вас убить")
    elif key == "nameless":
        p["nameseen"] = True
        log_add(g, u, f"{ce('nameless')} Безымянный: вы видите ники, когда вам предлагают кого-то убить")


def use_pick_text(g, u):
    return g["players"][u]


async def mg_send(g, u):
    p = g["players"][u]
    p["mg"]["t0"] = time.time()
    text, markup = mg_ui(g, u)
    m = await send(u, text, markup)
    p["mg_mid"] = m.message_id if m else None


def mg_ui(g, u):
    p = g["players"][u]
    mg = p["mg"]
    eid = g["eid"]
    k = mg["kind"]
    if k == "dice":
        rows = [[btn(str(i), f"mg:{eid}:{u}:{i}") for i in range(1, 4)],
                [btn(str(i), f"mg:{eid}:{u}:{i}") for i in range(4, 7)]]
        return (f"{ce('dice')} <b>Кубик.</b> Выберите число. Если выпадет оно — +1 сердце.", kb(*rows))
    if k == "demon":
        digits = [btn(str(i), f"mg:{eid}:{u}:{i}") for i in range(10)]
        return (f"{ce('demon')} <b>Бешеный демон.</b> Быстро наберите код: <code>{mg['code']}</code>\n"
                f"Быстро (до 5 сек) — +1 сердце, медленно — -1 сердце.\nВведено: {mg['buf'] or '—'}",
                kb(digits[:5], digits[5:]))
    if k == "death":
        rows = []
        for t in mg["targets"]:
            tp = g["players"][t]
            label = (tp["name"] or "Игрок")[:20] if p["nameseen"] else (tp["mask"] or "❔")
            rows.append([btn(label, f"mg:{eid}:{u}:{t}", None)])
        return (f"{ce('death')} <b>Игра в смерть.</b> Выберите, кто умрёт. Если не выберете, умрёте сами.", kb(*rows))
    if k == "potion":
        return (f"{ce('potion')} <b>Странное зелье.</b> 50/50: +1 сердце или -1 сердце. Выпить необязательно.",
                kb([btn("Выпить", f"mg:{eid}:{u}:p", "potion")]))
    if k == "mines":
        opened = set(mg["opened"])
        rows = []
        for r_ in range(3):
            row = []
            for c_ in range(3):
                i = r_ * 3 + c_
                label = "✅" if i in opened and i != mg["mine"] else ("💥" if i in opened else "⬜")
                row.append(btn(label, f"mg:{eid}:{u}:{i}"))
            rows.append(row)
        return (f"{ce('mines')} <b>Багнутые мины.</b> Откройте 3 безопасные клетки: +1 к максимуму сердец или +1 сердце. "
                f"Одна клетка — мина (-1 сердце). Участвовать необязательно.", kb(*rows))
    if k == "guess":
        mx = mg.get("max", 4)
        return (f"{ce(mg.get('icon', 'ist'))} <b>{mg['name']}</b> загадал число от 1 до {mx}. "
                f"Угадайте. Если не угадаете — -{mg['penalty']} сердце.",
                kb(*[[btn(str(i), f"mg:{eid}:{u}:{i}") for i in range(s, min(s + 5, mx + 1))] for s in range(1, mx + 1, 5)]))
    if k == "rps":
        return (f"{ce('gunt')} <b>Гунтхан Разрушительница</b>. Сыграйте в камень, ножницы, бумагу. "
                f"Если не победите — -2 сердца.",
                kb([btn("Камень", f"mg:{eid}:{u}:r"), btn("Ножницы", f"mg:{eid}:{u}:s"), btn("Бумага", f"mg:{eid}:{u}:p")]))
    return ("—", None)


async def mg_done(g, u, text):
    p = g["players"][u]
    p["mg"]["done"] = True
    await edit_p(u, p["mg_mid"], text, None)


async def mg_default(g, u):
    p = g["players"][u]
    mg = p["mg"]
    if mg["kind"] == "death" and p["alive"]:
        die(g, u)
        await mg_done(g, u, f"{ce('death')} Вы не выбрали и умерли сами.")
    elif mg["kind"] == "guess":
        hurt(g, u, mg["penalty"])
        await mg_done(g, u, f"{ce('cross')} Время вышло. -{mg['penalty']} сердце. Сердца: {hearts(p)}")
    elif mg["kind"] == "rps":
        hurt(g, u, 2)
        await mg_done(g, u, f"{ce('cross')} Время вышло. -2 сердца. Сердца: {hearts(p)}")
    else:
        await mg_done(g, u, f"{ce('info')} Время вышло.")


@r.callback_query(F.data.startswith("mg:"))
async def mg_cb(cb: CallbackQuery):
    _, eid, tu, act = cb.data.split(":", 3)
    eid, tu, uid = int(eid), int(tu), cb.from_user.id
    g = GAMES.get(eid)
    if not g or g["type"] != "doors" or uid != tu or uid not in g["players"]:
        return await cb.answer("Это не ваша мини-игра", show_alert=True)
    p = g["players"][uid]
    mg = p["mg"]
    if not mg or mg.get("done") or not p["alive"]:
        return await cb.answer("Уже недоступно", show_alert=True)
    k = mg["kind"]
    await cb.answer()
    if k == "dice":
        roll = random.randint(1, 6)
        if int(act) == roll:
            heal(g, uid, 1)
            res = f"{ce('check')} Выпало {roll}. Вы угадали: +1 сердце"
        else:
            res = f"{ce('cross')} Выпало {roll}. Не угадали."
        return await mg_done(g, uid, f"{ce('dice')} {res}\n{status_block(p)}")
    if k == "demon":
        if not act.isdigit() or len(mg["buf"]) >= 3:
            return
        mg["buf"] += act
        if len(mg["buf"]) < 3:
            text, markup = mg_ui(g, uid)
            return await edit_p(uid, p["mg_mid"], text, markup)
        if mg["buf"] == mg["code"]:
            if time.time() - mg.get("t0", time.time()) <= 5:
                heal(g, uid, 1)
                res = f"{ce('check')} Быстро! +1 сердце"
            else:
                hurt(g, uid, 1)
                res = f"{ce('cross')} Медленно: -1 сердце"
        else:
            hurt(g, uid, 1)
            res = f"{ce('cross')} Неверный код: -1 сердце"
        return await mg_done(g, uid, f"{ce('demon')} {res}\n{status_block(p)}")
    if k == "death":
        t = int(act)
        if t not in alive_ids(g):
            return
        kill_by(g, uid, t)
        if t == uid:
            res = f"{ce('death')} Вы выбрали смерть себя."
        else:
            res = f"{ce('death')} Вы выбрали цель. Она выбыла из игры."
            await send(t, f"{ce('death')} Вас выбрали в «Игре в смерть».")
        return await mg_done(g, uid, res)
    if k == "potion":
        if random.random() < 0.5:
            heal(g, uid, 1)
            res = f"{ce('check')} Зелье вылечило: +1 сердце"
        else:
            hurt(g, uid, 1)
            res = f"{ce('cross')} Зелье навредило: -1 сердце"
        return await mg_done(g, uid, f"{ce('potion')} {res}\n{status_block(p)}")
    if k == "mines":
        i = int(act)
        if i in mg["opened"]:
            return
        mg["opened"].append(i)
        if i == mg["mine"]:
            hurt(g, uid, 1)
            return await mg_done(g, uid, f"{ce('mines')} Мина! -1 сердце.\n{status_block(p)}")
        mg["safe"] += 1
        if mg["safe"] >= 3:
            if p["hp"] < p["maxhp"]:
                heal(g, uid, 1)
                res = "+1 сердце"
            else:
                p["maxhp"] += 1
                heal(g, uid, 1)
                res = "+1 к максимуму сердец"
            return await mg_done(g, uid, f"{ce('mines')} Вы прошли мины: {res}.\n{status_block(p)}")
        text, markup = mg_ui(g, uid)
        await edit_p(uid, p["mg_mid"], text, markup)
    if k == "guess":
        ok = int(act) == mg["secret"]
        if ok:
            return await mg_done(g, uid, f"{ce('check')} Вы угадали число {mg['secret']}! Монстр побеждён.\n{status_block(p)}")
        hurt(g, uid, mg["penalty"])
        return await mg_done(g, uid, f"{ce('cross')} Не угадали, было {mg['secret']}. -{mg['penalty']} сердце.\n{status_block(p)}")
    if k == "rps":
        mine = act
        bot_pick = random.choice(["r", "s", "p"])
        beats = {"r": "s", "s": "p", "p": "r"}
        names = {"r": "Камень", "s": "Ножницы", "p": "Бумага"}
        if beats[mine] == bot_pick:
            res = f"{ce('check')} Вы победили: {names[mine]} против {names[bot_pick]}."
        else:
            hurt(g, uid, mg["penalty"])
            res = f"{ce('cross')} Не победили: {names[mine]} против {names[bot_pick]}. -{mg['penalty']} сердца."
        return await mg_done(g, uid, f"{res}\n{status_block(p)}")


@r.callback_query(F.data.startswith("use:"))
async def use_cb(cb: CallbackQuery):
    _, eid, tu, act = cb.data.split(":", 3)
    eid, tu, uid = int(eid), int(tu), cb.from_user.id
    g = GAMES.get(eid)
    if not g or g["type"] != "doors" or uid != tu or uid not in g["players"]:
        return await cb.answer("Недоступно", show_alert=True)
    p = g["players"][uid]
    if not p["alive"]:
        return await cb.answer("Вы выбыли", show_alert=True)
    if act == "pancake" and "pancake" in p["bag"]:
        p["bag"].remove("pancake")
        p["hp"] = p["maxhp"]
        p["doors_n"] = 4 if "murka" in p["bag"] else 2
        msg = f"{ce('pancake')} Вы съели блинчик: сердца полностью восстановлены, теперь по 2 двери."
    elif act == "wand" and "wand" in p["bag"]:
        p["bag"].remove("wand")
        others = [x for x in p["bag"] if x != "wand"]
        if others:
            p["bag"].remove(random.choice(others))
        p["bag"].append("antidote")  # самый слабый предмет в замену
        msg = f"{ce('wand')} Палочка сработала: случайный предмет заменён на самый слабый."
    elif act == "dollc" and p.get("doll_target"):
        t = p["doll_target"]
        if g["players"][t]["x2"]:
            g["players"][t]["x2"] = False
            msg = f"{ce('doll')} Кукла отменена."
        else:
            msg = f"{ce('info')} Кукла уже сработала."
        p["doll_target"] = None
    elif act == "bookno" and "book" in p["bag"]:
        p["bag"].remove("book")
        msg = f"{ce('book')} Вы отказались от книги."
    else:
        return await cb.answer("Уже использовано", show_alert=True)
    await cb.answer()
    await send(uid, msg + "\n\n" + status_block(p))


async def finish_doors(g):
    P, eid = g["players"], g["eid"]
    alive = alive_ids(g)
    q("UPDATE events SET status='finished' WHERE id=?", eid)
    w = g.get("winner") or (alive[0] if len(alive) == 1 else None)
    if w is None:
        await publish_result(g, f"{ce('dkey')} «Бесконечные двери» #{eid} завершились без победителя.")
        return
    add_win(w, "doors", not g["private"])
    wname = h(P[w]["name"])
    done = f"{ce('dkey')} <b>Бесконечные двери завершены!</b>\n\nПобедитель: {wname}"
    await asyncio.gather(*[send(u, done) for u in P if u != w], return_exceptions=True)
    await confirm_winner(g, w)
    await publish_result(g, done)


# ───────────────────────────── планировщик ─────────────────────────────
async def scheduler():
    last_clean = 0
    while True:
        await asyncio.sleep(1)
        try:
            now = time.time()
            season_expire_check()
            for ev in allr("SELECT id, cfg, private FROM events WHERE status='registration'"):
                c = json.loads(ev["cfg"])
                if c.get("start_at") and now >= c["start_at"]:
                    res = await start_event(ev["id"], auto=True)
                    if res:
                        log.info("Старт события %s: %s", ev["id"], res)
                elif time.time() - ANN_COUNT.get(("t", ev["id"]), 0) > 10:
                    ANN_COUNT[("t", ev["id"])] = time.time()
                    cnt = one("SELECT COUNT(*) c FROM ev_players WHERE event_id=?", ev["id"])["c"]
                    if ANN_COUNT.get(ev["id"]) != cnt:
                        ANN_COUNT[ev["id"]] = cnt
                        if ev["private"]:
                            asyncio.create_task(update_group_ann(ev["id"]))
                        else:
                            asyncio.create_task(update_ann(ev["id"]))
            if now - last_clean > 3600:
                last_clean = now
                for uid in list(MENU):
                    MENU[uid] = {k: v for k, v in MENU[uid].items() if now - v < MENU_TTL}
                    if not MENU[uid]:
                        MENU.pop(uid, None)
        except Exception:
            log.exception("scheduler")


# ───────────────────────────── общий обработчик сообщений ─────────────────────────────
@r.message(F.chat.type == "private")
async def on_message(m: Message):
    uid = m.from_user.id
    if uid in ASTATE and (uid in ADMINS or ASTATE[uid].get("kind") in ("wiz", "season_name")):
        return await admin_input(m)
    if uid in NICKWAIT:
        if time.time() - NICKWAIT[uid][2] > NICK_TTL or not m.text:
            NICKWAIT.pop(uid, None)
        else:
            return await nick_input(m)
    if m.text and m.text.startswith("/"):
        return


@dp.errors()
async def on_error(event):
    exc = event.exception
    if isinstance(exc, TelegramForbiddenError):
        return True
    if isinstance(exc, TelegramBadRequest) and ("not modified" in str(exc) or "query is too old" in str(exc)):
        return True
    log.error("Необработанная ошибка: %r", exc, exc_info=exc)
    return True


async def main():
    dp.include_router(r)
    global BOT_USERNAME
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    for ev in allr("SELECT id FROM events WHERE status='running'"):
        q("UPDATE events SET status='aborted' WHERE id=?", ev["id"])
        for x in allr("SELECT user_id FROM ev_players WHERE event_id=?", ev["id"]):
            await send(x["user_id"], f"{ce('info')} Игра прервана из-за перезапуска бота.")
    asyncio.create_task(scheduler())
    log.info("Бот @%s запущен", BOT_USERNAME)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
