# -*- coding: utf-8 -*-
"""
CRYPTO MINER BOT — один файл.

Требования:  pip install "aiogram>=3.13"
Запуск:      задайте переменную окружения BOT_TOKEN (или BOT_TOCEN) и выполните  python bot.py

Особенности:
 • капча при первом входе (5 попыток, при провале — бан навсегда); прошедшие её больше не видят
 • главное меню: таймер до следующего майнинга, обновление, автообновление по окончании КД
 • майнинг открывается отдельным сообщением; нижняя кнопка «⛏ Майнить» делает то же самое
 • один активный майнер: КД зависят от категории (5 сек / 30 сек / 1 мин / 5 мин)
 • авто-майнинг активной карты на 10 / 30 / 60 минут за монеты, продлевается вручную, можно отключить
 • редкие находки при майнинге: Нефрит, Дракон, Масса, Звезда, Туманность
 • улучшения до 10 уровня без осколков; возвышение за 50 осколков (+20%) после 10 уровня
 • списки карт по 3 штуки, валюты по 5 штук — со стрелками и поиском
 • покупка монет и осколков за ⭐ (Telegram Stars)
 • курсы обновляются раз в минуту и колеблются вокруг значения, заданного админом
 • точный расчёт продажи по курсу
 • отзыв рассылок
 • премиум-эмодзи в тексте и на кнопках (с откатом на обычные, если недоступны)
"""
import asyncio
import html
import io
import json
import logging
import math
import os
import random
import sqlite3
import time
from datetime import datetime

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, LabeledPrice, Message, PreCheckoutQuery, ReplyKeyboardMarkup)

# ════════════════════════════ НАСТРОЙКИ ════════════════════════════
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("BOT_TOCEN", "")
ADMINS = {6977407005, 5068550043}
DB_PATH = os.getenv("DB_PATH", "miner.db")

CD_BY_CAT = [5, 30, 60, 300]   # КД по категориям: начальные, средние, продвинутые, элитные (сек)
RATE_INTERVAL = 60             # курсы меняются раз в минуту
START_COINS = 500              # стартовый баланс
SKIP_STARS = 1                 # цена пропуска КД в звёздах
BUY_SPREAD = 0.02              # комиссия при покупке валюты за монеты
MAX_LEVEL = 10
RARITY_MAX = 1                 # сколько раз карту можно возвысить
RARITY_MULT = 1.20             # +20% ко всем характеристикам за возвышение
ASC_COST = 50                  # осколков на возвышение
PAGE_CARDS = 3                 # карт в одном сообщении списка
PAGE_CUR = 5                   # валют в одном сообщении списка
CAPTCHA_TRIES = 5              # попыток капчи до бана
AUTO_BLOCK = [10, 25, 60, 150]  # монет за 10 минут авто-майнинга по категориям
AUTO_OPTIONS = [10, 30, 60]    # варианты длительности авто-майнинга (минуты)
# (осколки, звёзды) и (монеты, звёзды)
SHARD_PACKS = [(10, 10), (50, 45), (150, 120)]
COIN_PACKS = [(1000, 15), (5000, 60), (20000, 200)]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("miner")
BOT: Bot = None
PREMIUM_BTN = True
TIMERS = {}

KB_MINE = "⛏ Майнить"         # текст кнопки быстрого майнинга внизу

# ════════════════════════════ ЭМОДЗИ ════════════════════════════
EM = {
    "pick": ("5197371802136892976", "⛏"),
    "BTC": ("5247247771286654614", "🟠"),
    "Gram": ("5248979506395367605", "💎"),
    "HMSTR": ("5424874128156942041", "🐹"),
    "NOT": ("5246924008061947922", "🧱"),
    "DOGS": ("5247102536967541186", "🐕"),
    "ETH": ("5246974035841011942", "🔷"),
    "USDT": ("5247127636756420730", "💵"),
    "LTC": ("5276521671375738734", "🥈"),
    "PIXFI": ("5246714907579142244", "🎨"),
    "ARB": ("5246734003003742636", "🔵"),
    "Масса": ("5233572896063894161", "⚖️"),
    "Звезда": ("5233257349111625376", "🌟"),
    "Дракон": ("5233246628873254664", "🐉"),
    "Нефрит": ("5258395586536686807", "🟢"),
    "Туманность": ("5233250180811209173", "🌌"),
    "xp": ("5321440402157353076", "✨"),
    "coin": ("5190526908462292507", "🪙"),
    "miner": ("5314284333807202870", "🖥"),
    "shard": ("5204163575655975251", "💠"),
    "ok": ("5443121829289951215", "✅"),
    "no": ("5442825317632736996", "❌"),
    "back": ("5362072935966195148", "◀️"),
    "fail": ("5256070982732367753", "🚫"),
    "inv": ("5377478880577724584", "🎒"),
    "up": ("5373001317042101552", "📈"),
    "down": ("5361748661640372834", "📉"),
}


def e(k):
    i, f = EM[k]
    return f'<tg-emoji emoji-id="{i}">{f}</tg-emoji>'


# ════════════════════════════ КНОПКИ ════════════════════════════
def B(text, cb, emo=None, style=None):
    return {"t": text, "cb": cb, "e": emo, "s": style}


def BACK(cb):
    return B("Назад", cb, "back")


def render(rows, premium=None):
    premium = PREMIUM_BTN if premium is None else premium
    out = []
    for row in rows:
        r = []
        for b in row:
            kw = {}
            text = b["t"]
            emo = b["e"]
            if emo in EM:
                if premium:
                    kw["icon_custom_emoji_id"] = EM[emo][0]
                else:
                    text = f"{EM[emo][1]} {text}"
            elif emo:
                text = f"{emo} {text}"
            if b["s"]:
                kw["style"] = b["s"]
            r.append(InlineKeyboardButton(text=text, callback_data=b["cb"], **kw))
        out.append(r)
    return InlineKeyboardMarkup(inline_keyboard=out)


def quick_kb():
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=KB_MINE)]], resize_keyboard=True, is_persistent=True)


async def _fb(make):
    """Вызов с авто-откатом на обычные эмодзи, если премиум-иконки на кнопках не прошли."""
    global PREMIUM_BTN
    try:
        return await make(PREMIUM_BTN)
    except TelegramBadRequest as ex:
        s = str(ex).lower()
        if PREMIUM_BTN and ("emoji" in s or "icon" in s):
            log.warning("Премиум-иконки на кнопках недоступны, перехожу на обычные эмодзи: %s", ex)
            PREMIUM_BTN = False
            return await make(False)
        raise


async def show(ev, text, rows=None, toast=None, menu=False):
    """Изменяет сообщение (а не дублирует). menu=True — это главное меню (включается автообновление таймера)."""
    if isinstance(ev, CallbackQuery):
        uid = ev.from_user.id
        msg = ev.message
        try:
            await ev.answer(toast) if toast else await ev.answer()
        except Exception:
            pass
        if menu:
            x("UPDATE users SET menu_msg=?, menu_open=1 WHERE uid=?", (msg.message_id, uid))
            schedule_menu_update(uid)
        else:
            x("UPDATE users SET menu_open=0 WHERE uid=? AND menu_msg=?", (uid, msg.message_id))
        try:
            await _fb(lambda p: msg.edit_text(text, reply_markup=render(rows, p) if rows else None))
        except TelegramBadRequest as ex:
            if "not modified" in str(ex).lower():
                return
            await _fb(lambda p: BOT.send_message(msg.chat.id, text, reply_markup=render(rows, p) if rows else None))
    else:
        await _fb(lambda p: ev.answer(text, reply_markup=render(rows, p) if rows else None))


async def alert(ev, text):
    try:
        await ev.answer(text, show_alert=True)
    except Exception:
        pass


async def edit_prompt(data, text, rows=None):
    try:
        await _fb(lambda p: BOT.edit_message_text(text, chat_id=data["cid"], message_id=data["mid"],
                                                  reply_markup=render(rows, p) if rows else None))
    except TelegramBadRequest as ex:
        if "not modified" not in str(ex).lower():
            log.warning("edit_prompt: %s", ex)


async def del_msg(chat_id, mid):
    try:
        await BOT.delete_message(chat_id, mid)
    except Exception:
        pass


async def kill(m: Message):
    try:
        await m.delete()
    except Exception:
        pass


# ════════════════════════════ ФОРМАТЫ ════════════════════════════
def esc(s):
    return html.escape(str(s or ""))


def num(n):
    return f"{int(n):,}".replace(",", " ")


def short(n):
    n = float(n)
    if n >= 1e6:
        return (f"{n / 1e6:.2f}".rstrip("0").rstrip(".")) + "млн"
    if n >= 1e4:
        return (f"{n / 1e3:.1f}".rstrip("0").rstrip(".")) + "к"
    return num(n)


def fu(x):
    x = float(x)
    if x >= 1000:
        return num(x)
    s = f"{x:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def fp(p):
    p = float(p)
    return f"{p:.2f}" if p >= 100 else (f"{p:.4f}".rstrip("0").rstrip(".") or "0")


def floor4(x):
    return math.floor(x * 10000) / 10000


def ts_str(t):
    return datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M") if t else "—"


def fmt_left(sec):
    s = max(0, math.ceil(sec))
    m, s = divmod(s, 60)
    return f"{m}:{s:02d}"


# ════════════════════════════ КОНТЕНТ ════════════════════════════
# (символ, базовая цена, волатильность %)
CUR = [("DOGS", 0.5, 10), ("NOT", 0.9, 10), ("HMSTR", 1.5, 12), ("Gram", 2.5, 12), ("PIXFI", 4, 15),
       ("ARB", 8, 15), ("LTC", 15, 18), ("USDT", 1, 1), ("ETH", 80, 20), ("BTC", 200, 25),
       ("Нефрит", 6, 15), ("Дракон", 30, 18), ("Звезда", 300, 20), ("Масса", 400, 20), ("Туманность", 4000, 25)]
CUR_BASE = {s: b for s, b, v in CUR}
CUR_VOL = {s: v for s, b, v in CUR}
CUR_LOWER = {s.lower(): s for s, _, _ in CUR}
RARE = {"ARB", "LTC", "USDT", "ETH", "BTC", "Нефрит", "Дракон", "Звезда", "Масса", "Туманность"}

# редкие находки при майнинге: (валюта, шанс за цикл)
DROPS = [("Нефрит", 0.02), ("Дракон", 0.01), ("Масса", 0.001), ("Звезда", 0.001), ("Туманность", 0.0001)]

# (название, цена, валюта, шанс %, апгрейд Lv1→2, апгрейд Lv9→10)
CARDS_RAW = [
    ("GDX 1020", 500, "DOGS", 60, 200, 5000), ("FRt 11", 800, "NOT", 60, 300, 6000),
    ("KLM 07", 1200, "HMSTR", 61, 400, 7000), ("Zx 300", 1800, "Gram", 61, 500, 8000),
    ("BRQ 5", 2500, "DOGS", 62, 700, 10000), ("NTR 88", 3500, "NOT", 62, 900, 12000),
    ("PLX 21", 5000, "PIXFI", 63, 1200, 15000), ("VLM 44", 7000, "HMSTR", 63, 1500, 18000),
    ("QTZ 90", 10000, "Gram", 64, 2000, 25000), ("HX 500", 14000, "DOGS", 64, 2500, 30000),
    ("RVB 12", 20000, "LTC", 65, 3500, 40000), ("MKO 77", 28000, "NOT", 65, 4500, 50000),
    ("SPD 33", 38000, "PIXFI", 66, 6000, 65000), ("TGR 08", 50000, "ARB", 66, 8000, 80000),
    ("FLN 61", 70000, "HMSTR", 67, 10000, 100000), ("CRX 24", 95000, "USDT", 67, 13000, 130000),
    ("NVA 150", 130000, "LTC", 68, 18000, 180000), ("BLK 42", 180000, "ETH", 68, 24000, 240000),
    ("ZRD 09", 250000, "ARB", 69, 32000, 320000), ("OMG 71", 340000, "USDT", 69, 42000, 420000),
    ("VRT 55", 460000, "PIXFI", 70, 55000, 550000), ("KRN 18", 620000, "ETH", 70, 72000, 720000),
    ("AXN 93", 850000, "LTC", 71, 95000, 950000), ("DYN 60", 1100000, "BTC", 71, 120000, 1200000),
    ("OMN 01", 1500000, "ETH", 72, 160000, 1600000), ("TIT 77", 2000000, "BTC", 73, 210000, 2100000),
    ("GOD 11", 3000000, "USDT", 74, 300000, 3000000), ("INF 88", 4500000, "BTC", 75, 450000, 4500000),
    ("ETN 00", 6500000, "ETH", 76, 650000, 6500000), ("TYPE 9595", 10000000, "BTC", 80, 1000000, 10000000),
]
CATS = [("🌱 Начальные", 1, 8), ("⚙️ Средние", 9, 16), ("🔥 Продвинутые", 17, 24), ("👑 Элитные", 25, 30)]

CARDS = {}
for _i, (_n, _p, _s, _c, _ub, _ul) in enumerate(CARDS_RAW, start=1):
    _ch = _c / 100
    _ev = _ch + (1 - _ch) * 0.3
    _cat = next(k for k, (_, a, b) in enumerate(CATS) if a <= _i <= b)
    _payback = 200 + 100 * (_i - 1)   # минут окупаемости на Lv1 при непрерывном майнинге
    _power = _p / (_payback * _ev * 1.5 * CUR_BASE[_s]) * (CD_BY_CAT[_cat] / 60)
    CARDS[_i] = dict(id=_i, name=_n, price=_p, sym=_s, chance=_ch, ub=_ub,
                     g=(_ul / _ub) ** (1 / 8), power=round(_power, 8), legend=_i >= 27,
                     cat=_cat, cd=CD_BY_CAT[_cat])


def upg_cost(c, lvl):
    """Улучшение с уровня lvl на lvl+1 до 10 уровня: (монеты, XP, осколки=0)."""
    coins = int(round(c["ub"] * c["g"] ** (lvl - 1)))
    return coins, max(1, coins // 5), 0


def asc_cost(cid):
    return ASC_COST


def auto_cost(cid, minutes):
    """Стоимость авто-майнинга карты на minutes минут."""
    cat = CARDS[cid]["cat"]
    first = CATS[cat][1]
    block = AUTO_BLOCK[cat] * (1 + 0.03 * (cid - first))
    return max(1, int(round(block * minutes / 10)))


def unit_range(lvl):
    return 1 + lvl // 5, 2 + lvl // 3


def card_chance(c, lvl):
    return min(0.95, c["chance"] + 0.03 * (lvl - 1))


def cpower(c, tier):
    return c["power"] * (RARITY_MULT ** tier)


def cd_text(cid):
    cd = CARDS[cid]["cd"]
    return f"каждые {cd // 60} мин" if cd >= 60 else f"каждые {cd} сек"


def rarity_name(tier):
    return "обычная" if not tier else f"✨ высшая (+{int((RARITY_MULT ** tier - 1) * 100)}%)"


def lvl_need(n):
    return int(60 * (n - 1) ** 1.7)


def acc_level(xp_total):
    n = 1
    while lvl_need(n + 1) <= xp_total:
        n += 1
    return n


def p_bonus(u):
    return 0.05 * (acc_level(u["xp_total"]) // 10)


# ════════════════════════════ БАЗА ДАННЫХ ════════════════════════════
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
TABLES = ["users", "user_cards", "balances", "rates", "promos", "promo_used", "meta",
          "broadcasts", "bc_msgs", "captcha", "unban_requests"]

# миграции для уже существующих баз
MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN active_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN next_mine REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN mine_msg INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN menu_open INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_until REAL DEFAULT 0",
    "ALTER TABLE user_cards ADD COLUMN tier INTEGER DEFAULT 0",
    "ALTER TABLE rates ADD COLUMN anchor REAL",
    "ALTER TABLE captcha ADD COLUMN passed_at INTEGER DEFAULT 0",
]


def fix_rates(commit=True):
    for s, b, _ in CUR:
        db.execute("INSERT OR IGNORE INTO rates(sym, price, prev, anchor) VALUES(?,?,?,?)", (s, b, b, b))
    db.execute("UPDATE rates SET anchor=price WHERE anchor IS NULL")
    if commit:
        db.commit()


def init_db():
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS users(uid INTEGER PRIMARY KEY, name TEXT, username TEXT,
        coins INTEGER DEFAULT 0, shards INTEGER DEFAULT 0, xp INTEGER DEFAULT 0, xp_total INTEGER DEFAULT 0,
        mined INTEGER DEFAULT 0, stars INTEGER DEFAULT 0, joined INTEGER, last_seen INTEGER, menu_msg INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS user_cards(uid INTEGER, card_id INTEGER, level INTEGER DEFAULT 1,
        ready_at REAL DEFAULT 0, PRIMARY KEY(uid, card_id));
    CREATE TABLE IF NOT EXISTS balances(uid INTEGER, sym TEXT, amount REAL DEFAULT 0, PRIMARY KEY(uid, sym));
    CREATE TABLE IF NOT EXISTS rates(sym TEXT PRIMARY KEY, price REAL, prev REAL);
    CREATE TABLE IF NOT EXISTS promos(code TEXT PRIMARY KEY, kind TEXT, amount REAL, max_uses INTEGER DEFAULT 0,
        uses INTEGER DEFAULT 0, created INTEGER);
    CREATE TABLE IF NOT EXISTS promo_used(code TEXT, uid INTEGER, PRIMARY KEY(code, uid));
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
    CREATE TABLE IF NOT EXISTS broadcasts(bid INTEGER PRIMARY KEY AUTOINCREMENT, created INTEGER,
        title TEXT, sent INTEGER DEFAULT 0, revoked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS bc_msgs(bid INTEGER, uid INTEGER, mid INTEGER, PRIMARY KEY(bid, uid));
    CREATE TABLE IF NOT EXISTS captcha(uid INTEGER PRIMARY KEY, status TEXT, attempts INTEGER,
        a INTEGER, b INTEGER, ans INTEGER, msg INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS unban_requests(uid INTEGER PRIMARY KEY, status TEXT, created INTEGER);
    """)
    for stmt in MIGRATIONS:
        try:
            db.execute(stmt)
        except sqlite3.OperationalError:
            pass
    db.commit()
    fix_rates()
    # одноразовый сброс курсов к базовым ценам (админские значения не трогаем после этого)
    if meta_get("base_v2") is None:
        for s, b, _ in CUR:
            db.execute("UPDATE rates SET price=?, prev=?, anchor=? WHERE sym=?", (b, b, b, s))
        db.commit()
        meta_set("base_v2", "1")


def q(sql, a=()):
    return db.execute(sql, a).fetchall()


def q1(sql, a=()):
    return db.execute(sql, a).fetchone()


def x(sql, a=()):
    cur = db.execute(sql, a)
    db.commit()
    return cur


def meta_get(k, d=None):
    r = q1("SELECT v FROM meta WHERE k=?", (k,))
    return r["v"] if r else d


def meta_set(k, v):
    x("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def touch_user(u):
    now = int(time.time())
    if q1("SELECT uid FROM users WHERE uid=?", (u.id,)):
        x("UPDATE users SET name=?, username=?, last_seen=? WHERE uid=?", (u.full_name, u.username, now, u.id))
    else:
        x("INSERT INTO users(uid,name,username,coins,joined,last_seen) VALUES(?,?,?,?,?,?)",
          (u.id, u.full_name, u.username, START_COINS, now, now))


def get_user(uid):
    return q1("SELECT * FROM users WHERE uid=?", (uid,))


def bal(uid, sym):
    r = q1("SELECT amount FROM balances WHERE uid=? AND sym=?", (uid, sym))
    return r["amount"] if r else 0.0


def add_bal(uid, sym, amt):
    new = max(0.0, round(bal(uid, sym) + amt, 6))
    x("INSERT INTO balances(uid,sym,amount) VALUES(?,?,?) ON CONFLICT(uid,sym) DO UPDATE SET amount=excluded.amount",
      (uid, sym, new))


def add_xp(uid, n):
    x("UPDATE users SET xp=xp+?, xp_total=xp_total+? WHERE uid=?", (n, n, uid))


def owned(uid, cid):
    return q1("SELECT * FROM user_cards WHERE uid=? AND card_id=?", (uid, cid))


def active_row(uid):
    u = get_user(uid)
    if not u or not u["active_cid"]:
        return None
    return owned(uid, u["active_cid"])


def auto_on(u):
    """Работает ли авто-майнинг активной карты прямо сейчас."""
    return bool(u["auto_cid"]) and u["auto_until"] > time.time() and u["auto_cid"] == u["active_cid"]


def all_rates():
    return {r["sym"]: (r["price"], r["prev"]) for r in q("SELECT * FROM rates")}


def rate(sym):
    r = q1("SELECT price FROM rates WHERE sym=?", (sym,))
    return r["price"] if r else CUR_BASE[sym]


def anchor_of(sym):
    r = q1("SELECT anchor FROM rates WHERE sym=?", (sym,))
    return r["anchor"] if r and r["anchor"] else CUR_BASE[sym]


def export_db():
    data = {"version": 4, "time": int(time.time()), "tables": {}}
    for t in TABLES:
        data["tables"][t] = [dict(r) for r in q(f"SELECT * FROM {t}")]
    return json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")


def import_db(raw):
    data = json.loads(raw.decode("utf-8"))
    tables = data["tables"]
    try:
        db.execute("BEGIN")
        for t in TABLES:
            cols = {r["name"] for r in q(f"PRAGMA table_info({t})")}
            db.execute(f"DELETE FROM {t}")
            for row in tables.get(t, []):
                keys = [k for k in row if k in cols]
                if not keys:
                    continue
                db.execute(f"INSERT OR REPLACE INTO {t}({','.join(keys)}) VALUES({','.join('?' * len(keys))})",
                           [row[k] for k in keys])
        fix_rates(commit=False)
        db.commit()
    except Exception:
        db.rollback()
        raise


# ════════════════════════════ КУРСЫ ════════════════════════════
def band(sym):
    """Коридор колебаний вокруг значения, которое задал админ (или базы)."""
    a = anchor_of(sym)
    k = CUR_VOL[sym] / 200
    return a * (1 - k), a * (1 + k)


def set_rate(sym, value):
    """Админ задаёт любой курс: он становится центром колебаний."""
    value = round(max(float(value), 0.0001), 4)
    cur = rate(sym)
    x("UPDATE rates SET prev=?, price=?, anchor=? WHERE sym=?", (cur, value, value, sym))
    return value


def tick_rates():
    for s, _, vol in CUR:
        price = rate(s)
        lo, hi = band(s)
        k = vol / 200
        new = price * (1 + random.uniform(-k, k) * 0.5)
        new = max(round(min(max(new, lo), hi), 4), 0.0001)
        x("UPDATE rates SET prev=?, price=? WHERE sym=?", (price, new, s))


async def rate_loop():
    while True:
        try:
            wait = RATE_INTERVAL - (time.time() - float(meta_get("rates_ts", "0")))
            if wait > 0:
                await asyncio.sleep(wait)
            tick_rates()
            meta_set("rates_ts", time.time())
        except Exception:
            log.exception("rate_loop")
            await asyncio.sleep(30)


def sell_coins(amount, sym):
    """Сколько монет дадут за amount единиц sym по текущему курсу (вниз до целого)."""
    return int(math.floor(amount * rate(sym) + 1e-9))


def pct_amount(have, pct):
    """Количество для продажи в процентах от баланса — одна формула для превью и продажи."""
    return have if pct == 100 else floor4(have * pct / 100)


# ════════════════════════════ МАЙНИНГ ════════════════════════════
def card_income(c, lvl, tier, bonus):
    """Доход в минуту при непрерывном майнинге."""
    lo, hi = unit_range(lvl)
    ch = card_chance(c, lvl)
    ev = ch + (1 - ch) * 0.3
    per_cycle = (lo + hi) / 2 * cpower(c, tier) * (1 + bonus) * ev * rate(c["sym"])
    return per_cycle * 60 / c["cd"]


def mine_card(uid, cid, u):
    row = owned(uid, cid)
    c = CARDS[cid]
    lvl, tier = row["level"], row["tier"] or 0
    lo, hi = unit_range(lvl)
    full = random.randint(lo, hi) * cpower(c, tier) * (1 + p_bonus(u))
    ok = random.random() < card_chance(c, lvl)
    got = floor4(full if ok else full * 0.3)
    xp = max(1, int(full * rate(c["sym"]) / 10))
    shards = random.randint(1, 3) if random.random() < (0.15 if c["legend"] else 0.05) else 0
    add_bal(uid, c["sym"], got)
    drops = []
    for name, chance in DROPS:
        if random.random() < chance:
            add_bal(uid, name, 1)
            drops.append(name)
    x("UPDATE users SET xp=xp+?, xp_total=xp_total+?, shards=shards+?, mined=mined+1, next_mine=? WHERE uid=?",
      (xp, xp, shards, time.time() + c["cd"], uid))
    return dict(ok=ok, got=got, xp=xp, shards=shards, sym=c["sym"], name=c["name"], drops=drops)


def result_block(r):
    head = (f"{e('ok')} <b>Успех!</b>" if r["ok"] else f"{e('fail')} <b>Неудача</b> — выдано 30% награды")
    s = f"{head}\n{e(r['sym'])} +<b>{fu(r['got'])}</b> {r['sym']}\n{e('xp')} +{r['xp']} XP"
    if r["shards"]:
        s += f"\n{e('shard')} +{r['shards']} осколк."
    if r["drops"]:
        s += "\n🎁 Редкая находка: " + ", ".join(f"{e(d)} <b>{d}</b>" for d in r["drops"])
    return s


def mining_text(uid, result=None):
    """Текст и кнопки отдельного окна майнинга."""
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return (f"{e('miner')} <b>Нет активной карты</b>\n\nВыберите карту в «Мои карты».",
                [[B("Мои карты", "ol:c:0", "miner", "primary"), B("Меню", "menu_new", "🏠")]])
    now = time.time()
    left = u["next_mine"] - now
    if left > 0:
        status = f"⏳ До следующего майнинга: <b>{math.ceil(left)} сек.</b>"
    else:
        status = f"{e('ok')} <b>Готово к майнингу</b>"
    if auto_on(u):
        auto_line = f"🤖 Авто-майнинг: <b>{fmt_left(u['auto_until'] - now)}</b>"
    else:
        auto_line = "🤖 Авто-майнинг: выключен"
    parts = [f"{e('pick')} <b>Майнинг</b>", active_line(uid)]
    if result:
        parts.append(result)
    parts += [status, auto_line]
    if left > 0:
        first = B(f"Пропустить КД за {SKIP_STARS} ⭐", "skip", "⭐", "primary")
    else:
        first = B("Майнить", "md", "pick", "success")
    rows = [[first, B("Обновить", "mref", "🔄")],
            [B("Авто-майнинг", "auto", "miner"), B("Меню", "menu_new", "🏠")]]
    return "\n\n".join(parts), rows


async def send_mining(uid, chat_id):
    """Открывает новое окно майнинга (старое окно майнинга удаляется)."""
    old = q1("SELECT mine_msg FROM users WHERE uid=?", (uid,))
    if old and old["mine_msg"]:
        await del_msg(chat_id, old["mine_msg"])
    text, rows = mining_text(uid)
    sent = await _fb(lambda p: BOT.send_message(chat_id, text, reply_markup=render(rows, p)))
    x("UPDATE users SET mine_msg=? WHERE uid=?", (sent.message_id, uid))


def auto_screen(uid, notice=""):
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return ("Нет активной карты. Выберите карту в «Мои карты».",
                [[B("Мои карты", "ol:c:0", "miner", "primary")], [BACK("mref")]])
    now = time.time()
    on = auto_on(u)
    if on:
        status = f"✅ Работает, осталось <b>{fmt_left(u['auto_until'] - now)}</b>"
    else:
        status = "⏹ Выключен. Выберите время работы — карта будет майнить сама."
    lines = [f"{e('miner')} <b>Авто-майнинг</b>", active_line(uid), "", status, "",
             "<blockquote>" + "\n".join(
                 f"{m} мин — {e('coin')} {auto_cost(cid, m)}" if m < 60 else f"1 ч — {e('coin')} {auto_cost(cid, m)}"
                 for m in AUTO_OPTIONS) + "</blockquote>",
             f"{e('coin')} Баланс: <b>{num(u['coins'])}</b>",
             "Когда время выйдет, майнинг остановится. Продлите его, чтобы карта продолжила работу."]
    text = "\n".join(lines)
    if notice:
        text = notice + "\n\n" + text
    word = {10: "10 мин", 30: "30 мин", 60: "1 ч"}
    rows = [[B(f"{word[m]} · {auto_cost(cid, m)}", f"aset:{m}", "coin") for m in AUTO_OPTIONS]]
    if on:
        rows.append([B("Отключить", "aoff", "no", "danger")])
    rows.append([B("Обновить", "auto", "🔄", "primary"), BACK("mref")])
    return text, rows


def active_line(uid):
    row = active_row(uid)
    if not row:
        return f"{e('miner')} Активная карта: <b>не выбрана</b>"
    c = CARDS[row["card_id"]]
    return (f"{e('miner')} <b>{c['name']}</b> · Lv{row['level']} · "
            f"{e(c['sym'])} {c['sym']} · {cd_text(c['id'])}")


# ════════════════════════════ ЭКРАНЫ: ИГРОК ════════════════════════════
def cd_line(uid):
    u = get_user(uid)
    if not u["active_cid"]:
        return ""
    if auto_on(u):
        return f"🤖 Авто-майнинг: <b>{fmt_left(u['auto_until'] - time.time())}</b>"
    left = u["next_mine"] - time.time()
    if left > 0:
        return f"⏳ До следующего майнинга: <b>{fmt_left(left)}</b>"
    return f"{e('ok')} Готово к майнингу"


def main_menu(uid):
    u = get_user(uid)
    lvl = acc_level(u["xp_total"])
    text = (f"{e('miner')} <b>Crypto Miner</b>\n\n"
            f"Привет, <b>{esc(u['name'])}</b>!\n\n"
            f"{e('coin')} Монеты: <b>{num(u['coins'])}</b>\n"
            f"{e('shard')} Осколки: <b>{num(u['shards'])}</b>\n"
            f"{e('xp')} XP: <b>{num(u['xp'])}</b> · уровень: <b>{lvl}</b>\n\n"
            f"{active_line(uid)}\n{cd_line(uid)}")
    rows = [[B("Майнить", "mine", "pick", "success"), B("Обновить", "menu", "🔄", "primary")],
            [B("Мои карты", "ol:c:0", "miner", "primary"), B("Магазин", "shop", "coin", "success")],
            [B("Улучшения", "ol:u:0", "up", "primary"), B("Инвентарь", "inv", "inv", "primary")],
            [B("Донат", "don", "shard"), B("Профиль", "profile", "xp")],
            [B("Промокод", "promo", "🎟"), B("Помощь", "help", "❓")]]
    return text, rows


async def send_main(chat_id, uid, kb=False):
    """Новое главное меню в чате. /start пользователя не трогаем; старое меню бота удаляется."""
    if kb:
        await BOT.send_message(chat_id, "⛏ Нижняя кнопка «Майнить» — быстрый майнинг.", reply_markup=quick_kb())
    old = q1("SELECT menu_msg FROM users WHERE uid=?", (uid,))
    if old and old["menu_msg"]:
        await del_msg(chat_id, old["menu_msg"])
    text, rows = main_menu(uid)
    sent = await _fb(lambda p: BOT.send_message(chat_id, text, reply_markup=render(rows, p)))
    x("UPDATE users SET menu_msg=?, menu_open=1 WHERE uid=?", (sent.message_id, uid))
    schedule_menu_update(uid)


def schedule_menu_update(uid):
    t = TIMERS.pop(uid, None)
    if t and not t.done():
        t.cancel()
    TIMERS[uid] = asyncio.create_task(_menu_timer(uid))


async def _menu_timer(uid):
    """Ждёт окончания КД (или авто-майнинга) и сам обновляет главное меню, если оно открыто."""
    try:
        while True:
            u = get_user(uid)
            if not u or not u["menu_open"] or not u["menu_msg"] or not u["active_cid"]:
                return
            now = time.time()
            target = u["auto_until"] if auto_on(u) else u["next_mine"]
            if target > now:
                await asyncio.sleep(target - now + 0.5)
                continue
            text, rows = main_menu(uid)
            try:
                await _fb(lambda p: BOT.edit_message_text(text, chat_id=uid, message_id=u["menu_msg"],
                                                          reply_markup=render(rows, p)))
            except TelegramBadRequest:
                pass
            return
    except asyncio.CancelledError:
        return
    except Exception:
        log.exception("menu_timer")


async def auto_loop():
    """Авто-майнинг: карта майнит сама, пока не выйдет оплаченное время."""
    while True:
        try:
            now = time.time()
            for r in q("SELECT uid, auto_cid, auto_until, next_mine FROM users WHERE auto_cid>0"):
                uid, cid = r["uid"], r["auto_cid"]
                if r["auto_until"] <= now or not owned(uid, cid):
                    x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
                    try:
                        await BOT.send_message(
                            uid, f"⏹ Авто-майнинг карты <b>{CARDS[cid]['name']}</b> остановлен — время вышло.\n"
                                 f"Продлите его, чтобы карта продолжила работу.",
                            reply_markup=render([[B("Продлить", "auto", "miner", "primary")]]))
                    except Exception:
                        pass
                    schedule_menu_update(uid)
                    continue
                if r["next_mine"] <= now:
                    res = mine_card(uid, cid, get_user(uid))
                    if res["drops"]:
                        try:
                            await BOT.send_message(
                                uid, "🎁 Авто-майнинг нашёл: " + ", ".join(f"{e(d)} <b>{d}</b>" for d in res["drops"]))
                        except Exception:
                            pass
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("auto_loop")
            await asyncio.sleep(5)


def profile_screen(uid):
    u = get_user(uid)
    lvl = acc_level(u["xp_total"])
    nxt = lvl_need(lvl + 1)
    cnt = q1("SELECT COUNT(*) n FROM user_cards WHERE uid=?", (uid,))["n"]
    text = (f"{e('xp')} <b>Профиль</b>\n\n"
            f"Игрок: <b>{esc(u['name'])}</b>  <code>{uid}</code>\n"
            f"Уровень аккаунта: <b>{lvl}</b> · до следующего: {num(max(0, nxt - u['xp_total']))} XP\n"
            f"Бонус к добыче: <b>+{int(p_bonus(u) * 100)}%</b> (+5% за каждые 10 уровней)\n\n"
            f"{e('coin')} Монеты: <b>{num(u['coins'])}</b>\n"
            f"{e('xp')} XP: <b>{num(u['xp'])}</b> (всего заработано {num(u['xp_total'])})\n"
            f"{e('shard')} Осколки: <b>{num(u['shards'])}</b>\n"
            f"{e('miner')} Карт: <b>{cnt}/{len(CARDS)}</b>\n"
            f"{e('pick')} Циклов майнинга: <b>{num(u['mined'])}</b>\n"
            f"{active_line(uid)}\n"
            f"В игре с: {ts_str(u['joined'])}")
    return text, [[BACK("menu")]]


HELP_TEXT = (f"❓ <b>Помощь</b>\n\n"
             f"<b>Майнинг.</b> Выберите карту в «Мои карты» — она станет активной. "
             f"Нажмите «Майнить», когда карта готова. Нижняя кнопка делает то же самое.\n\n"
             f"<b>Авто-майнинг.</b> Карта майнит сама на 10 мин, 30 мин или 1 ч за монеты. "
             f"Когда время выходит, майнинг останавливается — продлите его.\n\n"
             f"<b>Улучшения.</b> До 10 уровня — за монеты и XP. Возвышение — за осколки.\n\n"
             f"<b>Редкие находки.</b> Во время майнинга могут выпасть Нефрит, Дракон, Масса, "
             f"Звезда и Туманность.")


def owned_screen(uid, page, mode):
    u = get_user(uid)
    cards = q("SELECT card_id, level, tier FROM user_cards WHERE uid=? ORDER BY card_id", (uid,))
    title = "Мои карты" if mode == "c" else "Улучшения"
    if not cards:
        return (f"{e('miner')} <b>{title}</b>\n\nУ вас пока нет карт.",
                [[B("Магазин", "shop", "coin", "success"), BACK("menu")]])
    pages = max(1, math.ceil(len(cards) / PAGE_CARDS))
    page = min(max(page, 0), pages - 1)
    chunk = cards[page * PAGE_CARDS:(page + 1) * PAGE_CARDS]
    hint = ("Нажмите карту, чтобы посмотреть или сделать её активной." if mode == "c"
            else "Нажмите карту, чтобы улучшить её.")
    lines = [f"{e('miner')} <b>{title}</b> · стр. {page + 1}/{pages}", hint, ""]
    rows = []
    for r in chunk:
        c = CARDS[r["card_id"]]
        lvl, tier = r["level"], r["tier"] or 0
        active = u["active_cid"] == c["id"]
        if mode == "c":
            mark = e("ok") + " " if active else ""
            tag = " · ✨" if tier else ""
            lines.append(f"{mark}<b>{c['name']}</b> · Lv{lvl}/{MAX_LEVEL}{tag} · {e(c['sym'])} {c['sym']} · "
                         f"≈{fu(card_income(c, lvl, tier, p_bonus(u)))}/мин")
        elif lvl < MAX_LEVEL:
            co, xp, _ = upg_cost(c, lvl)
            lines.append(f"<b>{c['name']}</b> Lv{lvl}→{lvl + 1}: {e('coin')}{short(co)} · {e('xp')}{short(xp)}")
        elif tier < RARITY_MAX:
            lines.append(f"<b>{c['name']}</b> · Lv{lvl} · ✨ возвысить ({ASC_COST} осколков)")
        else:
            lines.append(f"<b>{c['name']}</b> · {e('ok')} максимум")
        style = ("success" if active else None) if mode == "c" else None
        emo = ("ok" if active else c["sym"]) if mode == "c" else c["sym"]
        rows.append([B(f"{c['name']} · Lv{lvl}", f"card:{c['id']}:{mode}", emo, style)])
    if pages > 1:
        rows.append([B("‹", f"ol:{mode}:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"ol:{mode}:{(page + 1) % pages}")])
    rows.append([B("Магазин", "shop", "coin", "success"), BACK("menu")])
    lines.append(f"\n{e('coin')} {num(u['coins'])} · {e('xp')} {num(u['xp'])} · {e('shard')} {num(u['shards'])}")
    return "\n".join(lines), rows


def card_screen(uid, cid, mode):
    u = get_user(uid)
    c = CARDS[cid]
    row = owned(uid, cid)
    bonus = p_bonus(u)
    header = f"{e('miner')} <b>{c['name']}</b>  <i>№{cid}</i>\n"
    if not row:
        s = [header,
             f"Майнит: {e(c['sym'])} <b>{c['sym']}</b>",
             f"Частота: <b>{cd_text(cid)}</b>",
             f"Шанс успеха: <b>{int(c['chance'] * 100)}%</b>",
             f"\nЦена: {e('coin')} <b>{num(c['price'])}</b>",
             f"{e('coin')} Баланс: {num(u['coins'])}"]
        rows = [[B(f"Купить за {short(c['price'])}", f"buy:{cid}:{mode}", "coin",
                     "success" if u["coins"] >= c["price"] else None), BACK(f"cat:{c['cat']}:0")]]
        return "\n".join(s), rows

    lvl, tier = row["level"], row["tier"] or 0
    lo, hi = unit_range(lvl)
    active = u["active_cid"] == cid
    s = [header,
         f"Майнит: {e(c['sym'])} <b>{c['sym']}</b>",
         f"Частота: <b>{cd_text(cid)}</b>",
         f"Редкость: <b>{rarity_name(tier)}</b>",
         f"Уровень: <b>{lvl}/{MAX_LEVEL}</b>",
         f"Шанс успеха: <b>{int(card_chance(c, lvl) * 100)}%</b>",
         f"За цикл: <b>{fu(lo * cpower(c, tier) * (1 + bonus))}–{fu(hi * cpower(c, tier) * (1 + bonus))}</b> {c['sym']}",
         f"Доход ≈ {e('coin')} <b>{fu(card_income(c, lvl, tier, bonus))}</b>/мин",
         f"Статус: {e('ok') + ' активна' if active else 'не активна'}"]
    rows = []
    if active:
        rows.append([B("Карта активна", "noop", "ok", "success"), B("Авто-майнинг", "auto", "miner", "primary")])
    else:
        rows.append([B("Сделать активной", f"act:{cid}:{mode}", "pick", "success")])
    if lvl < MAX_LEVEL:
        co, xp, _ = upg_cost(c, lvl)
        s.append(f"\nДо Lv{lvl + 1}: {e('coin')} {num(co)} · {e('xp')} {num(xp)} XP")
        s.append(f"У вас: {e('coin')} {num(u['coins'])} · {e('xp')} {num(u['xp'])}")
        can = u["coins"] >= co and u["xp"] >= xp
        rows.append([B(f"Улучшить до Lv{lvl + 1}", f"upg:{cid}:{mode}", "up", "success" if can else "primary")])
    elif tier < RARITY_MAX:
        s.append(f"\n✨ <b>Возвышение редкости</b>: {e('shard')} {ASC_COST} осколков → карта снова Lv1, "
                 f"все характеристики +{int((RARITY_MULT - 1) * 100)}%")
        s.append(f"У вас осколков: {e('shard')} {num(u['shards'])}")
        rows.append([B(f"Возвысить за {ASC_COST}", f"asc:{cid}:{mode}", "shard",
                       "success" if u["shards"] >= ASC_COST else "primary")])
    else:
        s.append(f"\n{e('ok')} Максимальный уровень и редкость")
    back = {"s": f"cat:{c['cat']}:0", "c": "ol:c:0", "u": "ol:u:0"}[mode]
    rows.append([BACK(back)])
    return "\n".join(s), rows


def shop_screen(uid):
    u = get_user(uid)
    have = {r["card_id"] for r in q("SELECT card_id FROM user_cards WHERE uid=?", (uid,))}
    text = (f"{e('miner')} <b>Магазин карт</b>\n\nВыберите категорию.\n\n"
            f"{e('coin')} Баланс: <b>{num(u['coins'])}</b>")
    rows = []
    for i, (n, a, b) in enumerate(CATS):
        got = sum(1 for k in range(a, b + 1) if k in have)
        btn = B(f"{n} · {got}/{b - a + 1}", f"cat:{i}:0", None, "primary")
        if i % 2 == 0:
            rows.append([btn])
        else:
            rows[-1].append(btn)
    rows.append([B("Монеты и осколки ⭐", "don", "coin", "success"), BACK("menu")])
    return text, rows


def cat_screen(uid, ci, page=0):
    u = get_user(uid)
    name, a, b = CATS[ci]
    have = {r["card_id"] for r in q("SELECT card_id FROM user_cards WHERE uid=?", (uid,))}
    ids = list(range(a, b + 1))
    pages = max(1, math.ceil(len(ids) / PAGE_CARDS))
    page = min(max(page, 0), pages - 1)
    chunk = ids[page * PAGE_CARDS:(page + 1) * PAGE_CARDS]
    lines = [f"{e('miner')} <b>{name}</b> · стр. {page + 1}/{pages}\n"]
    rows = []
    for k in chunk:
        c = CARDS[k]
        mark = e("ok") if k in have else ""
        lines.append(f"<b>{k}. {c['name']}</b> {mark}\n   {e('coin')} {short(c['price'])} · {e(c['sym'])} {c['sym']} · "
                     f"шанс {int(c['chance'] * 100)}% · {cd_text(k)}")
        rows.append([B(f"{c['name']} · {short(c['price'])}", f"card:{k}:s", "ok" if k in have else c["sym"],
                       "success" if (k not in have and u["coins"] >= c["price"]) else None)])
    if pages > 1:
        rows.append([B("‹", f"cat:{ci}:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"cat:{ci}:{(page + 1) % pages}")])
    rows.append([BACK("shop")])
    lines.append(f"\n{e('coin')} Баланс: <b>{num(u['coins'])}</b>")
    return "\n".join(lines), rows


# ════════════════════════════ ВАЛЮТЫ: СПИСКИ, ПОИСК ════════════════════════════
def cur_screen(uid, mode, page=0):
    """Список валют по 5 штук. mode: buy — покупка, sell — продажа, inv — инвентарь."""
    query = meta_get(f"cq:{uid}:{mode}", "") or ""
    rts = all_rates()
    syms = [s for s, _, _ in CUR]
    if mode == "sell":
        syms = [s for s in syms if bal(uid, s) > 0]
    if query:
        syms = [s for s in syms if query.lower() in s.lower()]
    title = {"buy": "Покупка валюты", "sell": "Продажа валюты", "inv": "Инвентарь · валюты"}[mode]
    pages = max(1, math.ceil(len(syms) / PAGE_CUR))
    page = min(max(page, 0), pages - 1)
    chunk = syms[page * PAGE_CUR:(page + 1) * PAGE_CUR]
    left = max(0, int(RATE_INTERVAL - (time.time() - float(meta_get("rates_ts", "0")))))

    head = f"{e('inv') if mode == 'inv' else e('up')} <b>{title}</b> · стр. {page + 1}/{pages}"
    if query:
        head += f"\nПоиск: <i>{esc(query)}</i>"
    lines, rows = [], []
    for s in chunk:
        p, pr = rts[s]
        trend = e("up") if p >= pr else e("down")
        if mode == "buy":
            lines.append(f"{e(s)} <b>{s}</b> {fp(p)} {trend} · у вас {fu(bal(uid, s))}")
            rows.append([B(f"{s} · {fp(p)}", f"buyc:{s}", s, "success")])
        elif mode == "sell":
            a = bal(uid, s)
            lines.append(f"{e(s)} <b>{s}</b>: {fu(a)} ≈ {e('coin')} {num(sell_coins(a, s))}")
            rows.append([B(f"{s} · {fu(a)}", f"sellc:{s}", s, "danger")])
        else:
            lines.append(f"{e(s)} <b>{s}</b> {fp(p)} {trend} · {fu(bal(uid, s))}")
    if not chunk:
        lines.append("Ничего не найдено." if query else "Пока пусто — добывайте валюту на картах.")

    body = "\n".join(lines)
    if mode in ("buy", "inv"):
        body += f"\n⏱ курс через {left} сек."
    text = f"{head}\n\n<blockquote>{body}</blockquote>"
    if mode == "buy":
        text += f"\n{e('coin')} Баланс: <b>{num(get_user(uid)['coins'])}</b>"
    if mode == "sell":
        total = sum(sell_coins(bal(uid, s), s) for s, _, _ in CUR if bal(uid, s) > 0)
        if total:
            rows.append([B(f"Продать всё ≈ {short(total)}", "sellall", "coin", "danger")])

    if pages > 1:
        rows.append([B("‹", f"cl:{mode}:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"cl:{mode}:{(page + 1) % pages}")])
    rows.append([B("Поиск", f"srch:{mode}", "🔍"), B("Сброс поиска", f"clr:{mode}", "✖")])
    if mode == "inv":
        rows.append([B("Купить", "cl:buy:0", "up", "success"), B("Продать", "cl:sell:0", "down", "danger")])
        rows.append([B("Обновить курс", "invr", "🔄", "primary"), BACK("menu")])
    else:
        rows.append([BACK("cl:inv:0")])
    return text, rows


def buy_screen(uid, sym, notice=""):
    u = get_user(uid)
    p = rate(sym)
    text = (f"{e(sym)} <b>Покупка {sym}</b>\n\n"
            f"Курс: {fp(p)} {e('coin')} · с комиссией {int(BUY_SPREAD * 100)}%: <b>{fp(p * (1 + BUY_SPREAD))}</b>\n"
            f"У вас: {e(sym)} {fu(bal(uid, sym))} {sym}\n"
            f"{e('coin')} Баланс: <b>{num(u['coins'])}</b>\n\nНа сколько монет купить?")
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("100", f"bd:{sym}:100", "coin"), B("1 000", f"bd:{sym}:1000", "coin")],
            [B("10 000", f"bd:{sym}:10000", "coin"), B("Все монеты", f"bd:{sym}:max", "coin", "success")],
            [B("✏️ Ввести сумму", f"bm:{sym}", None, "primary")],
            [BACK("cl:buy:0")]]
    return text, rows


def sell_screen(uid, sym, notice=""):
    have = bal(uid, sym)
    p = rate(sym)
    text = (f"{e(sym)} <b>Продажа {sym}</b>\n\nКурс: {fp(p)} {e('coin')}\n"
            f"У вас: {e(sym)} <b>{fu(have)}</b> ≈ {e('coin')} <b>{num(sell_coins(have, sym))}</b>")
    preview = "\n".join(f"{pc}% → {num(sell_coins(pct_amount(have, pc), sym))} монет" for pc in (25, 50, 100))
    text += f"\n\n<blockquote>{preview}</blockquote>\nСколько продать?"
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("25%", f"sd:{sym}:25", "down"), B("50%", f"sd:{sym}:50", "down")],
            [B("100%", f"sd:{sym}:100", "down", "danger")],
            [B("✏️ Ввести количество", f"sm:{sym}", None, "primary")],
            [BACK("cl:sell:0")]]
    return text, rows


def do_buy(uid, sym, spend):
    u = get_user(uid)
    if spend <= 0:
        return False, "Сумма должна быть больше нуля"
    if spend > u["coins"]:
        return False, f"Не хватает монет: у вас {num(u['coins'])}"
    units = floor4(spend / (rate(sym) * (1 + BUY_SPREAD)))
    if units <= 0:
        return False, "Слишком маленькая сумма"
    x("UPDATE users SET coins=coins-? WHERE uid=?", (spend, uid))
    add_bal(uid, sym, units)
    return True, f"{e('ok')} Куплено <b>{fu(units)}</b> {sym} за {e('coin')} {num(spend)}"


def sell_units(uid, sym, amount):
    """Продаёт amount единиц sym; возвращает полученные монеты."""
    coins = sell_coins(amount, sym)
    add_bal(uid, sym, -amount)
    x("UPDATE users SET coins=coins+? WHERE uid=?", (coins, uid))
    if sym in RARE and coins > 0:
        add_xp(uid, max(1, coins // 20))
    return coins


def do_sell(uid, sym, amount):
    have = bal(uid, sym)
    if amount <= 0:
        return False, "Количество должно быть больше нуля"
    if amount > have + 1e-9:
        return False, f"Не хватает {sym}: у вас {fu(have)}"
    amount = min(amount, have)
    coins = sell_coins(amount, sym)
    if coins < 1:
        return False, "Слишком маленькая сумма для продажи"
    sell_units(uid, sym, amount)
    return True, f"{e('ok')} Продано <b>{fu(amount)}</b> {sym} за {e('coin')} <b>{num(coins)}</b>"


# ════════════════════════════ КАПЧА ════════════════════════════
def cap_row(uid):
    return q1("SELECT * FROM captcha WHERE uid=?", (uid,))


CAPTCHA_EMOJI = ["🦁", "🐯", "🐱", "🐼", "🐹", "🦊", "🐮", "🐷", "🐗", "🦄", "🐴", "🫎",
                 "🐸", "🐢", "🦕", "🐉", "🐑", "🦏", "🦛", "🦒", "🐅"]


def new_question():
    """Возвращает (индекс целевого эмодзи, 9 индексов для сетки кнопок)."""
    target = random.randrange(len(CAPTCHA_EMOJI))
    others = [i for i in range(len(CAPTCHA_EMOJI)) if i != target]
    grid = [target] + random.sample(others, 8)
    random.shuffle(grid)
    return target, grid


def captcha_text(target, left):
    return (f"🤖 <b>Проверка</b>\n\nПодтвердите, что вы не бот.\n"
            f"Нажмите на эмодзи <b>{CAPTCHA_EMOJI[target]}</b>\n\n"
            f"Попыток осталось: <b>{left}</b>")


def unban_row(uid):
    return q1("SELECT * FROM unban_requests WHERE uid=?", (uid,))


async def ban_notice(chat_id, uid):
    """Сообщение заблокированному пользователю: заявка на разбан или её статус."""
    ur = unban_row(uid)
    if not ur:
        text = ("⛔ <b>Доступ заблокирован навсегда</b>\n\n"
                "Если вы считаете, что это ошибка, отправьте заявку на разбан администраторам.")
        rows = [[B("📨 Заявка на разбан", "ban_req", None, "primary")]]
    elif ur["status"] == "pending":
        text = "⏳ Заявка на разбан уже отправлена. Ждите решения администраторов."
        rows = None
    else:
        text = "⛔ Заявка на разбан отклонена администраторами."
        rows = None
    await _fb(lambda p: BOT.send_message(chat_id, text, reply_markup=render(rows, p) if rows else None))


async def send_captcha(chat_id, uid, edit_mid=None):
    row = cap_row(uid)
    target, grid = new_question()
    status = row["status"] if row else "pending"
    attempts = row["attempts"] if row else CAPTCHA_TRIES
    x("INSERT INTO captcha(uid,status,attempts,a,b,ans,msg) VALUES(?,?,?,0,0,?,0) "
      "ON CONFLICT(uid) DO UPDATE SET ans=excluded.ans",
      (uid, status, attempts, target))
    text = captcha_text(target, attempts)
    rows = [[B(CAPTCHA_EMOJI[i], f"cp:{i}") for i in grid[r * 3:(r + 1) * 3]] for r in range(3)]
    if edit_mid:
        await _fb(lambda p: BOT.edit_message_text(text, chat_id=chat_id, message_id=edit_mid,
                                                  reply_markup=render(rows, p)))
    else:
        if row and row["msg"]:
            await del_msg(chat_id, row["msg"])
        sent = await _fb(lambda p: BOT.send_message(chat_id, text, reply_markup=render(rows, p)))
        x("UPDATE captcha SET msg=? WHERE uid=?", (sent.message_id, uid))


# ════════════════════════════ РОУТЕРЫ ════════════════════════════
early = Router()      # быстрая кнопка майнинга — самая первая
router = Router()
ar = Router()
ar.message.filter(F.from_user.id.in_(ADMINS))
ar.callback_query.filter(F.from_user.id.in_(ADMINS))
INVOICES = {}
PENDING_BC = {}
PANEL_MSG = {}


class S(StatesGroup):
    promo = State()
    buy_amt = State()
    sell_amt = State()
    search = State()
    a_rate = State()
    a_give = State()
    a_reset = State()
    a_find = State()
    a_bc_target = State()
    a_bc_text = State()
    a_import = State()
    a_promo_new = State()


class Gate(BaseMiddleware):
    """Капча: пока пользователь её не прошёл, он ничего не может делать. Бан — навсегда."""

    async def __call__(self, handler, event, data):
        u = data.get("event_from_user")
        if u is None or u.is_bot or u.id in ADMINS:
            return await handler(event, data)
        row = cap_row(u.id)
        status = row["status"] if row else None
        if status == "passed":
            return await handler(event, data)
        if status == "banned":
            if isinstance(event, CallbackQuery):
                if event.data == "ban_req":
                    return await handler(event, data)
                await alert(event, "Доступ заблокирован")
                return None
            if isinstance(event, Message):
                await ban_notice(event.chat.id, u.id)
            return None
        if isinstance(event, CallbackQuery):
            if event.data and event.data.startswith("cp:"):
                return await handler(event, data)
            await alert(event, "Сначала пройдите проверку")
            if not (row and row["msg"]):
                await send_captcha(event.message.chat.id, u.id)
            return None
        if isinstance(event, Message):
            is_start = (event.text or "").startswith("/start")
            if is_start or not (row and row["msg"]):
                await send_captcha(event.chat.id, u.id)
            else:
                await BOT.send_message(event.chat.id, "⬆️ Сначала пройдите проверку, выбрав ответ под сообщением.")
            return None
        return None


class Touch(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = data.get("event_from_user")
        if u and not u.is_bot:
            touch_user(u)
        return await handler(event, data)


class ClearState(BaseMiddleware):
    async def __call__(self, handler, event, data):
        st = data.get("state")
        if st:
            await st.clear()
        return await handler(event, data)


@router.callback_query(F.data.startswith("cp:"))
async def h_captcha(ev: CallbackQuery):
    uid = ev.from_user.id
    row = cap_row(uid)
    if not row or row["status"] == "banned":
        return await ev.answer()
    if row["status"] == "passed":
        return await ev.answer("Проверка уже пройдена")
    opt = int(ev.data.split(":")[1])
    chat_id = ev.message.chat.id
    if opt == row["ans"]:
        x("UPDATE captcha SET status='passed', msg=0, passed_at=? WHERE uid=?", (int(time.time()), uid))
        await ev.answer("✅ Верно")
        try:
            await BOT.edit_message_text("✅ Проверка пройдена!", chat_id=chat_id, message_id=ev.message.message_id)
        except Exception:
            pass
        await send_main(chat_id, uid, kb=True)
        return
    att = row["attempts"] - 1
    if att <= 0:
        x("UPDATE captcha SET status='banned', attempts=0 WHERE uid=?", (uid,))
        await ev.answer("Доступ заблокирован навсегда", show_alert=True)
        try:
            await BOT.edit_message_text("⛔ Доступ заблокирован навсегда.", chat_id=chat_id,
                                        message_id=ev.message.message_id)
        except Exception:
            pass
        await ban_notice(chat_id, uid)
        return
    x("UPDATE captcha SET attempts=? WHERE uid=?", (att, uid))
    await ev.answer(f"❌ Неверно, попыток осталось: {att}")
    await send_captcha(chat_id, uid, edit_mid=ev.message.message_id)


@router.callback_query(F.data == "ban_req")
async def h_ban_req(ev: CallbackQuery):
    uid = ev.from_user.id
    row = cap_row(uid)
    if not row or row["status"] != "banned":
        return await ev.answer()
    if unban_row(uid):
        return await alert(ev, "Заявка уже отправлена")
    x("INSERT INTO unban_requests(uid,status,created) VALUES(?,?,?)", (uid, "pending", int(time.time())))
    await ev.answer("Заявка отправлена ✅")
    try:
        await BOT.edit_message_text("⏳ Заявка на разбан отправлена. Ждите решения администраторов.",
                                    chat_id=ev.message.chat.id, message_id=ev.message.message_id)
    except Exception:
        pass
    text = (f"📨 <b>Заявка на разбан</b>\n\n{esc(ev.from_user.full_name)} @{esc(ev.from_user.username or '—')}\n"
            f"ID: <code>{uid}</code>")
    rows = [[B("Разбанить", f"ub:ok:{uid}", "ok", "success"), B("Отклонить", f"ub:no:{uid}", "no", "danger")]]
    for admin in ADMINS:
        try:
            await _fb(lambda p, a=admin: BOT.send_message(a, text, reply_markup=render(rows, p)))
        except Exception:
            log.warning("Не удалось отправить заявку админу %s", admin)


@ar.callback_query(F.data.startswith("ub:"))
async def h_unban_decide(ev: CallbackQuery):
    _, action, uid = ev.data.split(":")
    uid = int(uid)
    ur = unban_row(uid)
    if not ur or ur["status"] != "pending":
        return await alert(ev, "Заявка уже обработана")
    if action == "ok":
        x("UPDATE captcha SET status='pending', attempts=?, msg=0 WHERE uid=?", (CAPTCHA_TRIES, uid))
        x("UPDATE unban_requests SET status='approved' WHERE uid=?", (uid,))
        notice = "✅ Заявка одобрена. Нажмите /start и пройдите проверку заново."
        verdict = "✅ Разбанен"
    else:
        x("UPDATE unban_requests SET status='rejected' WHERE uid=?", (uid,))
        notice = "❌ Заявка на разбан отклонена администраторами."
        verdict = "❌ Заявка отклонена"
    try:
        await BOT.send_message(uid, notice)
    except Exception:
        pass
    await show(ev, f"{verdict}: <code>{uid}</code>", None)


# ---------- быстрый майнинг (нижняя кнопка) ----------
@early.message(F.text == KB_MINE)
async def h_quick(m: Message, state: FSMContext):
    await state.clear()
    await kill(m)
    await send_mining(m.from_user.id, m.chat.id)


# ---------- основное ----------
@router.message(CommandStart())
@router.message(Command("menu"))
async def h_start(m: Message, state: FSMContext):
    await state.clear()
    await send_main(m.chat.id, m.from_user.id, kb=True)  # команду /start в чате не удаляем


@router.callback_query(F.data == "noop")
async def h_noop(ev: CallbackQuery):
    await ev.answer()


@router.callback_query(F.data == "menu")
async def h_menu(ev: CallbackQuery):
    t, r = main_menu(ev.from_user.id)
    await show(ev, t, r, menu=True)


@router.callback_query(F.data == "menu_new")
async def h_menu_new(ev: CallbackQuery):
    await ev.answer()
    await send_main(ev.message.chat.id, ev.from_user.id)


@router.callback_query(F.data == "profile")
async def h_profile(ev: CallbackQuery):
    t, r = profile_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "help")
async def h_help(ev: CallbackQuery):
    await show(ev, HELP_TEXT, [[BACK("menu")]])


# ---------- майнинг ----------
@router.callback_query(F.data == "mine")
async def h_mine(ev: CallbackQuery):
    await ev.answer()
    await send_mining(ev.from_user.id, ev.message.chat.id)


@router.callback_query(F.data == "mref")
async def h_mref(ev: CallbackQuery):
    t, r = mining_text(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "md")
async def h_mine_do(ev: CallbackQuery):
    uid = ev.from_user.id
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return await alert(ev, "Нет активной карты")
    if u["next_mine"] - time.time() > 0:
        return await alert(ev, "Карта ещё перезаряжается")
    c = CARDS[cid]
    lv0 = acc_level(u["xp_total"])
    r = mine_card(uid, cid, u)
    lv1 = acc_level(get_user(uid)["xp_total"])
    result = result_block(r)
    if lv1 > lv0:
        result += f"\n🎉 Новый уровень аккаунта: <b>{lv1}</b>!"
    result = f"<b>{c['name']}</b>\n{result}"
    t, rows = mining_text(uid, result)
    await show(ev, t, rows)


@router.callback_query(F.data == "skip")
async def h_skip(ev: CallbackQuery):
    uid = ev.from_user.id
    row = active_row(uid)
    if not row:
        return await alert(ev, "Нет активной карты")
    c = CARDS[row["card_id"]]
    await send_invoice(ev, "Пропуск КД", f"Мгновенно сбросить перезарядку карты {c['name']}", "skip", SKIP_STARS)


# ---------- авто-майнинг ----------
@router.callback_query(F.data == "auto")
async def h_auto(ev: CallbackQuery):
    t, r = auto_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("aset:"))
async def h_aset(ev: CallbackQuery):
    uid = ev.from_user.id
    minutes = int(ev.data.split(":")[1])
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return await alert(ev, "Нет активной карты")
    cost = auto_cost(cid, minutes)
    if u["coins"] < cost:
        t, r = auto_screen(uid, f"{e('no')} Не хватает монет: нужно {num(cost)}, у вас {num(u['coins'])}")
        return await show(ev, t, r)
    now = time.time()
    base = max(now, u["auto_until"]) if u["auto_cid"] == cid else now
    x("UPDATE users SET coins=coins-?, auto_cid=?, auto_until=? WHERE uid=?",
      (cost, cid, base + minutes * 60, uid))
    schedule_menu_update(uid)
    word = "1 ч" if minutes == 60 else f"{minutes} мин"
    t, r = auto_screen(uid, f"{e('ok')} Авто-майнинг включён на <b>{word}</b> · списано {e('coin')} {cost}")
    await show(ev, t, r)


@router.callback_query(F.data == "aoff")
async def h_aoff(ev: CallbackQuery):
    uid = ev.from_user.id
    x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
    schedule_menu_update(uid)
    t, r = auto_screen(uid, f"{e('ok')} Авто-майнинг отключён")
    await show(ev, t, r)


# ---------- Stars / донат ----------
async def send_invoice(ev, title, desc, payload, stars):
    uid = ev.from_user.id
    msg = await BOT.send_invoice(uid, title=title, description=desc, payload=payload, provider_token="",
                                 currency="XTR", prices=[LabeledPrice(label=title, amount=stars)])
    INVOICES[uid] = msg.message_id
    await ev.answer("Счёт отправлен ниже ⬇️")


@router.callback_query(F.data == "don")
async def h_don(ev: CallbackQuery):
    u = get_user(ev.from_user.id)
    text = (f"{e('shard')} <b>Донат-магазин</b>\n\n"
            f"<b>Осколки</b> нужны для возвышения редкости карты: после 10 уровня карта начинает заново "
            f"с 1 уровня, но все характеристики +{int((RARITY_MULT - 1) * 100)}% (стоимость {ASC_COST}, один раз).\n\n"
            f"<b>Монеты</b> нужны для улучшений и авто-майнинга.\n\n"
            f"{e('coin')} Монеты: <b>{num(u['coins'])}</b> · {e('shard')} Осколки: <b>{num(u['shards'])}</b>")
    rows = [[B(f"{sh} осколков — {st} ⭐", f"pay:{i}", "shard", "primary")] for i, (sh, st) in enumerate(SHARD_PACKS)]
    rows += [[B(f"{cn} монет — {st} ⭐", f"payc:{i}", "coin", "success")] for i, (cn, st) in enumerate(COIN_PACKS)]
    rows.append([BACK("menu")])
    await show(ev, text, rows)


@router.callback_query(F.data.startswith("pay:"))
async def h_pay(ev: CallbackQuery):
    sh, st = SHARD_PACKS[int(ev.data.split(":")[1])]
    await send_invoice(ev, f"{sh} осколков", f"Пакет из {sh} осколков", f"shards:{sh}", st)


@router.callback_query(F.data.startswith("payc:"))
async def h_payc(ev: CallbackQuery):
    cn, st = COIN_PACKS[int(ev.data.split(":")[1])]
    await send_invoice(ev, f"{num(cn)} монет", f"Пакет из {num(cn)} монет", f"coins:{cn}", st)


@router.pre_checkout_query()
async def h_precheckout(q_: PreCheckoutQuery):
    p = q_.invoice_payload
    ok = True
    if p == "skip":
        ok = active_row(q_.from_user.id) is not None
    await q_.answer(ok=ok, error_message=None if ok else "Карта не найдена")


@router.message(F.successful_payment)
async def h_paid(m: Message):
    uid = m.from_user.id
    p = m.successful_payment
    payload = p.invoice_payload
    x("UPDATE users SET stars=stars+? WHERE uid=?", (p.total_amount, uid))
    old = INVOICES.pop(uid, None)
    if old:
        await del_msg(m.chat.id, old)
    await kill(m)
    if payload == "skip":
        x("UPDATE users SET next_mine=0 WHERE uid=?", (uid,))
        text = f"{e('ok')} КД сброшен. Майнить можно прямо сейчас!"
        rows = [[B("Майнить", "mine", "pick", "success")]]
        schedule_menu_update(uid)
    elif payload.startswith("coins:"):
        cn = int(payload.split(":")[1])
        x("UPDATE users SET coins=coins+? WHERE uid=?", (cn, uid))
        text = f"{e('ok')} Спасибо! Начислено {e('coin')} <b>{num(cn)}</b> монет."
        rows = [[B("В донат-магазин", "don", "shard")], [BACK("menu")]]
    else:
        sh = int(payload.split(":")[1])
        x("UPDATE users SET shards=shards+? WHERE uid=?", (sh, uid))
        text = f"{e('ok')} Спасибо! Начислено {e('shard')} <b>{sh}</b> осколков."
        rows = [[B("В донат-магазин", "don", "shard")], [BACK("menu")]]
    await _fb(lambda pr: BOT.send_message(m.chat.id, text, reply_markup=render(rows, pr)))


# ---------- карты и магазин ----------
@router.callback_query(F.data == "shop")
async def h_shop(ev: CallbackQuery):
    t, r = shop_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("cat:"))
async def h_cat(ev: CallbackQuery):
    _, ci, page = ev.data.split(":")
    t, r = cat_screen(ev.from_user.id, int(ci), int(page))
    await show(ev, t, r)


@router.callback_query(F.data.startswith("ol:"))
async def h_ol(ev: CallbackQuery):
    _, mode, page = ev.data.split(":")
    t, r = owned_screen(ev.from_user.id, int(page), mode)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("card:"))
async def h_card(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    t, r = card_screen(ev.from_user.id, int(cid), mode)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("buy:"))
async def h_buy_card(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    cid = int(cid)
    uid = ev.from_user.id
    c = CARDS[cid]
    u = get_user(uid)
    if owned(uid, cid):
        return await alert(ev, "Эта карта у вас уже есть")
    if u["coins"] < c["price"]:
        return await alert(ev, f"Не хватает монет: нужно {num(c['price'])}, у вас {num(u['coins'])}")
    x("UPDATE users SET coins=coins-? WHERE uid=?", (c["price"], uid))
    x("INSERT INTO user_cards(uid,card_id,level,ready_at,tier) VALUES(?,?,1,0,0)", (uid, cid))
    if not u["active_cid"]:
        x("UPDATE users SET active_cid=? WHERE uid=?", (cid, uid))
    t, r = card_screen(uid, cid, mode)
    await show(ev, f"{e('ok')} <b>Карта куплена!</b>\n\n" + t, r, toast="Карта куплена ✅")


@router.callback_query(F.data.startswith("act:"))
async def h_act(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    cid = int(cid)
    uid = ev.from_user.id
    if not owned(uid, cid):
        return await alert(ev, "У вас нет этой карты")
    u = get_user(uid)
    # авто-майнинг привязан к активной карте: при смене карты он отключается
    if u["auto_cid"] and u["auto_cid"] != cid:
        x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
    x("UPDATE users SET active_cid=? WHERE uid=?", (cid, uid))
    schedule_menu_update(uid)
    t, r = card_screen(uid, cid, mode)
    await show(ev, t, r, toast=f"{CARDS[cid]['name']} активна ✅")


@router.callback_query(F.data.startswith("upg:"))
async def h_upg(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    cid = int(cid)
    uid = ev.from_user.id
    row = owned(uid, cid)
    if not row:
        return await alert(ev, "У вас нет этой карты")
    lvl = row["level"]
    if lvl >= MAX_LEVEL:
        return await alert(ev, "Максимальный уровень")
    c = CARDS[cid]
    u = get_user(uid)
    co, xp, _ = upg_cost(c, lvl)
    lack = []
    if u["coins"] < co:
        lack.append(f"монет: {num(co - u['coins'])}")
    if u["xp"] < xp:
        lack.append(f"XP: {num(xp - u['xp'])}")
    if lack:
        return await alert(ev, "Не хватает " + ", ".join(lack))
    x("UPDATE users SET coins=coins-?, xp=xp-? WHERE uid=?", (co, xp, uid))
    x("UPDATE user_cards SET level=level+1 WHERE uid=? AND card_id=?", (uid, cid))
    t, r = card_screen(uid, cid, mode)
    await show(ev, f"{e('ok')} <b>Улучшено до Lv{lvl + 1}!</b>\n\n" + t, r, toast=f"Lv{lvl + 1} ✅")


@router.callback_query(F.data.startswith("asc:"))
async def h_asc(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    cid = int(cid)
    uid = ev.from_user.id
    row = owned(uid, cid)
    if not row:
        return await alert(ev, "У вас нет этой карты")
    tier = row["tier"] or 0
    if row["level"] < MAX_LEVEL or tier >= RARITY_MAX:
        return await alert(ev, "Редкость пока нельзя возвысить")
    cost = asc_cost(cid)
    u = get_user(uid)
    if u["shards"] < cost:
        return await alert(ev, f"Не хватает осколков: нужно {cost}, у вас {u['shards']}")
    x("UPDATE users SET shards=shards-? WHERE uid=?", (cost, uid))
    x("UPDATE user_cards SET tier=tier+1, level=1 WHERE uid=? AND card_id=?", (uid, cid))
    t, r = card_screen(uid, cid, mode)
    await show(ev, f"{e('ok')} <b>Редкость повышена!</b>\n\n" + t, r, toast="✨ Возвышено")


# ---------- инвентарь / валюты ----------
@router.callback_query(F.data == "inv")
async def h_inv(ev: CallbackQuery):
    t, r = cur_screen(ev.from_user.id, "inv", 0)
    await show(ev, f"{e('inv')} <b>Инвентарь</b>\n{active_line(ev.from_user.id)}\n\n" + t, r)


@router.callback_query(F.data.startswith("cl:"))
async def h_cl(ev: CallbackQuery):
    _, mode, page = ev.data.split(":")
    t, r = cur_screen(ev.from_user.id, mode, int(page))
    await show(ev, t, r)


@router.callback_query(F.data == "invr")
async def h_invr(ev: CallbackQuery):
    t, r = cur_screen(ev.from_user.id, "inv", 0)
    await show(ev, t, r, toast="Курс обновлён 🔄")


@router.callback_query(F.data.startswith("srch:"))
async def h_srch(ev: CallbackQuery, state: FSMContext):
    mode = ev.data.split(":")[1]
    await show(ev, "🔍 <b>Поиск валюты</b>\n\nОтправьте название или его часть, например <code>нек</code>.",
               [[BACK(f"cl:{mode}:0")]])
    await state.set_state(S.search)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, mode=mode)


@router.message(S.search, F.text)
async def h_search_text(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    await kill(m)
    meta_set(f"cq:{m.from_user.id}:{data['mode']}", m.text.strip()[:30])
    t, r = cur_screen(m.from_user.id, data["mode"], 0)
    await edit_prompt(data, t, r)


@router.callback_query(F.data.startswith("clr:"))
async def h_clr(ev: CallbackQuery):
    mode = ev.data.split(":")[1]
    meta_set(f"cq:{ev.from_user.id}:{mode}", "")
    t, r = cur_screen(ev.from_user.id, mode, 0)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("buyc:"))
async def h_buyc(ev: CallbackQuery):
    t, r = buy_screen(ev.from_user.id, ev.data.split(":")[1])
    await show(ev, t, r)


@router.callback_query(F.data.startswith("bd:"))
async def h_bd(ev: CallbackQuery):
    _, sym, amt = ev.data.split(":")
    uid = ev.from_user.id
    spend = get_user(uid)["coins"] if amt == "max" else int(amt)
    ok, msg = do_buy(uid, sym, spend)
    t, r = buy_screen(uid, sym, msg if ok else f"{e('no')} {msg}")
    await show(ev, t, r)


@router.callback_query(F.data.startswith("bm:"))
async def h_bm(ev: CallbackQuery, state: FSMContext):
    sym = ev.data.split(":")[1]
    await show(ev, f"✏️ <b>Покупка {sym}</b>\n\nОтправьте сумму в монетах целым числом, например <code>2500</code>.",
               [[BACK(f"buyc:{sym}")]])
    await state.set_state(S.buy_amt)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, sym=sym)


@router.message(S.buy_amt, F.text)
async def h_buy_amt(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    await kill(m)
    uid = m.from_user.id
    raw = m.text.strip().replace(" ", "")
    if not raw.isdigit():
        notice = f"{e('no')} Нужно целое число, например 2500."
    else:
        ok, msg = do_buy(uid, data["sym"], int(raw))
        notice = msg if ok else f"{e('no')} {msg}"
    t, r = buy_screen(uid, data["sym"], notice)
    await edit_prompt(data, t, r)


@router.callback_query(F.data.startswith("sellc:"))
async def h_sellc(ev: CallbackQuery):
    t, r = sell_screen(ev.from_user.id, ev.data.split(":")[1])
    await show(ev, t, r)


@router.callback_query(F.data.startswith("sd:"))
async def h_sd(ev: CallbackQuery):
    _, sym, pct = ev.data.split(":")
    uid = ev.from_user.id
    amount = pct_amount(bal(uid, sym), int(pct))
    ok, msg = do_sell(uid, sym, amount)
    t, r = sell_screen(uid, sym, msg if ok else f"{e('no')} {msg}")
    await show(ev, t, r)


@router.callback_query(F.data.startswith("sm:"))
async def h_sm(ev: CallbackQuery, state: FSMContext):
    sym = ev.data.split(":")[1]
    await show(ev, f"✏️ <b>Продажа {sym}</b>\n\nОтправьте количество {sym} (можно дробное), например <code>0.5</code>.",
               [[BACK(f"sellc:{sym}")]])
    await state.set_state(S.sell_amt)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, sym=sym)


@router.message(S.sell_amt, F.text)
async def h_sell_amt(m: Message, state: FSMContext):
    data = await state.get_data()
    await state.clear()
    await kill(m)
    uid = m.from_user.id
    try:
        amount = float(m.text.strip().replace(" ", "").replace(",", "."))
    except ValueError:
        amount = None
    if amount is None:
        notice = f"{e('no')} Нужно число, например 0.5."
    else:
        ok, msg = do_sell(uid, data["sym"], amount)
        notice = msg if ok else f"{e('no')} {msg}"
    t, r = sell_screen(uid, data["sym"], notice)
    await edit_prompt(data, t, r)


@router.callback_query(F.data == "sellall")
async def h_sellall(ev: CallbackQuery):
    uid = ev.from_user.id
    total, parts = 0, []
    for s, _, _ in CUR:
        a = bal(uid, s)
        if a > 0 and sell_coins(a, s) >= 1:
            c = sell_units(uid, s, a)
            total += c
            parts.append(f"{e(s)} {fu(a)} {s} → {e('coin')} {num(c)}")
    if not parts:
        return await alert(ev, "Нечего продавать")
    text = f"{e('ok')} <b>Всё продано</b>\n\n<blockquote>" + "\n".join(parts) + \
           f"</blockquote>\n\nИтого: {e('coin')} <b>{num(total)}</b>"
    await show(ev, text, [[BACK("cl:inv:0")]])


# ---------- промокод ----------
@router.callback_query(F.data == "promo")
async def h_promo(ev: CallbackQuery, state: FSMContext):
    await show(ev, "🎟 <b>Промокод</b>\n\nОтправьте промокод сообщением.", [[BACK("menu")]])
    await state.set_state(S.promo)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


def apply_promo(uid, code):
    code = code.strip().upper()
    p = q1("SELECT * FROM promos WHERE code=?", (code,))
    if not p:
        return False, f"{e('no')} Такого промокода нет."
    if q1("SELECT 1 FROM promo_used WHERE code=? AND uid=?", (code, uid)):
        return False, f"{e('no')} Вы уже использовали этот промокод."
    if p["max_uses"] and p["uses"] >= p["max_uses"]:
        return False, f"{e('no')} Лимит активаций исчерпан."
    x("INSERT INTO promo_used(code,uid) VALUES(?,?)", (code, uid))
    x("UPDATE promos SET uses=uses+1 WHERE code=?", (code,))
    return True, f"{e('ok')} Промокод активирован!\nНаграда: {reward_text(p['kind'], p['amount'], uid)}"


def reward_text(kind, amount, uid=None):
    if kind == "coins":
        if uid:
            x("UPDATE users SET coins=coins+? WHERE uid=?", (int(amount), uid))
        return f"{e('coin')} {num(amount)} монет"
    if kind == "xp":
        if uid:
            add_xp(uid, int(amount))
        return f"{e('xp')} {num(amount)} XP"
    if kind == "shards":
        if uid:
            x("UPDATE users SET shards=shards+? WHERE uid=?", (int(amount), uid))
        return f"{e('shard')} {num(amount)} осколков"
    if uid:
        add_bal(uid, kind, float(amount))
    return f"{e(kind)} {fu(amount)} {kind}"


@router.message(S.promo, F.text)
async def h_promo_text(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    ok, text = apply_promo(m.from_user.id, m.text)
    await state.clear()
    await edit_prompt(data, "🎟 <b>Промокод</b>\n\n" + text, [[B("Ещё промокод", "promo", "🎟"), BACK("menu")]])


# ════════════════════════════ АДМИН-ПАНЕЛЬ ════════════════════════════
def stats():
    now = time.time()
    r = q1("SELECT COUNT(*) n, COALESCE(SUM(coins),0) coins, COALESCE(SUM(shards),0) shards, "
           "COALESCE(SUM(mined),0) mined, COALESCE(SUM(stars),0) stars FROM users")
    r2 = q1("SELECT SUM(last_seen>?) d1, SUM(last_seen>?) d7, SUM(joined>?) new FROM users",
            (now - 86400, now - 7 * 86400, now - 86400))
    cards = q1("SELECT COUNT(*) n FROM user_cards")["n"]
    promos = q1("SELECT COUNT(*) n FROM promos")["n"]
    return r, r2, cards, promos


def panel_screen():
    r, r2, _, _ = stats()
    text = (f"🛠 <b>Админ-панель</b>\n\n👥 Игроков: <b>{r['n']}</b> · онлайн за 24ч: <b>{r2['d1'] or 0}</b>\n"
            f"{e('coin')} Монет в игре: <b>{short(r['coins'])}</b>\n⭐ Получено звёзд: <b>{r['stars']}</b>\n\nВыберите раздел:")
    rows = [[B("Статистика", "a:stats", "📊"), B("Игроки", "a:users", "👥")],
            [B("Курсы", "a:rates", "up", "primary"), B("Выдать", "a:give", "coin", "success")],
            [B("Сбросы", "a:reset", "🔄", "danger"), B("Промокоды", "a:promo", "🎟")],
            [B("Рассылка", "a:bc", "📢"), B("Рассылки", "a:bcl", "🗂")],
            [B("База данных", "a:db", "🗄"), B("В меню игры", "menu_new", "pick")],
            [B("Заявки на разбан", "a:ub", "🚫", "primary")]]
    return text, rows


@ar.message(Command("panel"))
async def a_cmd_panel(m: Message, state: FSMContext):
    await state.clear()
    await kill(m)
    old = PANEL_MSG.pop(m.from_user.id, None)
    if old:
        await del_msg(m.chat.id, old)
    t, r = panel_screen()
    sent = await _fb(lambda p: BOT.send_message(m.chat.id, t, reply_markup=render(r, p)))
    PANEL_MSG[m.from_user.id] = sent.message_id


@ar.callback_query(F.data == "a:home")
async def a_home(ev: CallbackQuery):
    t, r = panel_screen()
    await show(ev, t, r)


@ar.callback_query(F.data == "a:stats")
async def a_stats(ev: CallbackQuery):
    r, r2, cards, promos = stats()
    top = q("SELECT card_id, COUNT(*) n FROM user_cards GROUP BY card_id ORDER BY n DESC LIMIT 5")
    tops = "\n".join(f"  {CARDS[t['card_id']]['name']} — {t['n']}" for t in top) or "  —"
    text = (f"📊 <b>Статистика</b>\n\n👥 Всего игроков: <b>{r['n']}</b>\n"
            f"🟢 Онлайн 24ч: {r2['d1'] or 0} · 7д: {r2['d7'] or 0}\n🆕 Новых за 24ч: {r2['new'] or 0}\n\n"
            f"{e('coin')} Монет суммарно: {num(r['coins'])}\n{e('shard')} Осколков: {num(r['shards'])}\n"
            f"{e('miner')} Карт куплено: {cards}\n{e('pick')} Циклов майнинга: {num(r['mined'])}\n"
            f"⭐ Звёзд получено: {r['stars']}\n🎟 Промокодов: {promos}\n\n<b>Популярные карты:</b>\n{tops}")
    await show(ev, text, [[BACK("a:home")]])


def user_card_text(uid):
    u = get_user(uid)
    if not u:
        return None
    cnt = q1("SELECT COUNT(*) n FROM user_cards WHERE uid=?", (uid,))["n"]
    bals = "\n".join(f"  {e(r['sym'])} {r['sym']}: {fu(r['amount'])}" for r in
                     q("SELECT * FROM balances WHERE uid=? AND amount>0", (uid,))) or "  —"
    return (f"👤 <b>{esc(u['name'])}</b> @{esc(u['username'] or '—')}\nID: <code>{uid}</code>\n"
            f"Уровень: {acc_level(u['xp_total'])} · XP: {num(u['xp'])} (всего {num(u['xp_total'])})\n"
            f"{e('coin')} {num(u['coins'])} · {e('shard')} {num(u['shards'])} · карт: {cnt}\n"
            f"Циклов: {num(u['mined'])} · ⭐ {u['stars']}\nВ игре с {ts_str(u['joined'])}, был {ts_str(u['last_seen'])}\n\n"
            f"<b>Валюты:</b>\n{bals}")


@ar.callback_query(F.data == "a:users")
async def a_users(ev: CallbackQuery, state: FSMContext):
    top = q("SELECT * FROM users ORDER BY xp_total DESC LIMIT 10")
    text = "👥 <b>Игроки</b> (топ-10 по опыту)\n\n" + "\n".join(
        f"{i}. {esc(u['name'])} · <code>{u['uid']}</code> · ур. {acc_level(u['xp_total'])} · {short(u['coins'])} {e('coin')}"
        for i, u in enumerate(top, 1)) + "\n\nЧтобы посмотреть игрока — нажмите «Найти» и отправьте его ID."
    await show(ev, text, [[B("Найти по ID", "a:find", "🔎", "primary")], [BACK("a:home")]])


@ar.callback_query(F.data == "a:find")
async def a_find(ev: CallbackQuery, state: FSMContext):
    await show(ev, "🔎 Отправьте ID игрока.", [[BACK("a:users")]])
    await state.set_state(S.a_find)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


@ar.message(S.a_find, F.text)
async def a_find_do(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    await state.clear()
    t = user_card_text(int(m.text)) if m.text.strip().lstrip("-").isdigit() else None
    await edit_prompt(data, t or f"{e('no')} Игрок не найден.", [[BACK("a:users")]])


# ---------- курсы ----------
@ar.callback_query(F.data == "a:rates")
async def a_rates(ev: CallbackQuery):
    rts = all_rates()
    text = "📈 <b>Курсы</b>\n\n" + "\n".join(
        f"{e(s)} <b>{s}</b>: {fp(rts[s][0])} (центр {fp(anchor_of(s))})" for s, _, _ in CUR)
    text += "\n\nКурс колеблется в небольшом коридоре вокруг центра. Выберите валюту:"
    rows, line = [], []
    for s, _, _ in CUR:
        line.append(B(s, f"a:rate:{s}", s))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([B("Все к базе", "a:rall", "🔄", "danger"), BACK("a:home")])
    await show(ev, text, rows)


def rate_admin(sym, notice=""):
    p, pr = all_rates()[sym]
    lo, hi = band(sym)
    text = (f"{e(sym)} <b>{sym}</b>\n\nТекущий курс: <b>{fp(p)}</b> (было {fp(pr)})\n"
            f"Центр колебаний: <b>{fp(anchor_of(sym))}</b>\n"
            f"Колеблется в диапазоне: {fp(lo)} – {fp(hi)}\n"
            f"<i>Задать можно любое значение — оно станет новым центром.</i>")
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("+5%", f"a:rs:{sym}:p5", "up", "success"), B("+10%", f"a:rs:{sym}:p10", "up", "success")],
            [B("−5%", f"a:rs:{sym}:m5", "down", "danger"), B("−10%", f"a:rs:{sym}:m10", "down", "danger")],
            [B("Задать вручную", f"a:rset:{sym}", "✏️"), B("К базе", f"a:rs:{sym}:base", "🔄")],
            [BACK("a:rates")]]
    return text, rows


@ar.callback_query(F.data.startswith("a:rate:"))
async def a_rate(ev: CallbackQuery):
    t, r = rate_admin(ev.data.split(":")[2])
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:rs:"))
async def a_rs(ev: CallbackQuery):
    _, _, sym, op = ev.data.split(":")
    p = rate(sym)
    new = {"p5": p * 1.05, "p10": p * 1.10, "m5": p * 0.95, "m10": p * 0.90, "base": CUR_BASE[sym]}[op]
    set_rate(sym, new)
    t, r = rate_admin(sym, f"{e('ok')} Курс изменён")
    await show(ev, t, r)


@ar.callback_query(F.data == "a:rall")
async def a_rall(ev: CallbackQuery):
    for s, b, _ in CUR:
        x("UPDATE rates SET prev=price, price=?, anchor=? WHERE sym=?", (b, b, s))
    await show(ev, f"{e('ok')} Все курсы сброшены к базовым.", [[BACK("a:rates")]])


@ar.callback_query(F.data.startswith("a:rset:"))
async def a_rset(ev: CallbackQuery, state: FSMContext):
    sym = ev.data.split(":")[2]
    await show(ev, f"✏️ Отправьте новый курс для <b>{sym}</b> (любое положительное число).",
               [[BACK(f"a:rate:{sym}")]])
    await state.set_state(S.a_rate)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, sym=sym)


@ar.message(S.a_rate, F.text)
async def a_rset_do(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    try:
        v = float(m.text.replace(",", "."))
        if v <= 0:
            raise ValueError
    except ValueError:
        return await edit_prompt(data, f"{e('no')} Нужно положительное число. Попробуйте снова.",
                                 [[BACK(f"a:rate:{data['sym']}")]])
    await state.clear()
    new = set_rate(data["sym"], v)
    t, r = rate_admin(data["sym"], f"{e('ok')} Установлено: {fp(new)}")
    await edit_prompt(data, t, r)


# ---------- выдача ----------
@ar.callback_query(F.data == "a:give")
async def a_give(ev: CallbackQuery):
    text = "💰 <b>Выдать</b>\n\nЧто выдаём? (отрицательное число — забрать)"
    rows = [[B("Монеты", "a:gv:coins", "coin", "success"), B("XP", "a:gv:xp", "xp")],
            [B("Осколки", "a:gv:shards", "shard"), B("Карта", "a:gv:card", "miner")]]
    line = []
    for s, _, _ in CUR:
        line.append(B(s, f"a:gv:{s}", s))
        if len(line) == 3:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([BACK("a:home")])
    await show(ev, text, rows)


@ar.callback_query(F.data.startswith("a:gv:"))
async def a_gv(ev: CallbackQuery, state: FSMContext):
    kind = ev.data.split(":")[2]
    if kind == "card":
        hint = "Отправьте: <code>ID номер_карты</code> (1–30). Пример: <code>123456 5</code>"
    else:
        hint = ("Отправьте: <code>ID количество</code>. Вместо ID можно написать <code>all</code> — всем игрокам.\n"
                "Пример: <code>123456 1000</code>")
    await show(ev, f"💰 Выдача: <b>{kind}</b>\n\n{hint}", [[BACK("a:give")]])
    await state.set_state(S.a_give)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, kind=kind)


def give(uid, kind, amount):
    if kind == "coins":
        x("UPDATE users SET coins=MAX(0,coins+?) WHERE uid=?", (int(amount), uid))
    elif kind == "xp":
        if amount >= 0:
            add_xp(uid, int(amount))
        else:
            x("UPDATE users SET xp=MAX(0,xp+?) WHERE uid=?", (int(amount), uid))
    elif kind == "shards":
        x("UPDATE users SET shards=MAX(0,shards+?) WHERE uid=?", (int(amount), uid))
    elif kind == "card":
        cid = int(amount)
        if cid in CARDS and not owned(uid, cid):
            x("INSERT INTO user_cards(uid,card_id,level,ready_at,tier) VALUES(?,?,1,0,0)", (uid, cid))
            if not get_user(uid)["active_cid"]:
                x("UPDATE users SET active_cid=? WHERE uid=?", (cid, uid))
    else:
        add_bal(uid, kind, float(amount))


@ar.message(S.a_give, F.text)
async def a_give_do(m: Message, state: FSMContext):
    data = await state.get_data()
    kind = data["kind"]
    await kill(m)
    try:
        a, b = m.text.split()
        amount = float(b.replace(",", "."))
        if kind == "card" and int(amount) not in CARDS:
            raise ValueError
        targets = [r["uid"] for r in q("SELECT uid FROM users")] if a.lower() == "all" else [int(a)]
        if a.lower() != "all" and not get_user(targets[0]):
            return await edit_prompt(data, f"{e('no')} Игрок {targets[0]} не найден.", [[BACK("a:give")]])
    except Exception:
        return await edit_prompt(data, f"{e('no')} Неверный формат. Пример: <code>123456 1000</code>",
                                 [[BACK("a:give")]])
    await state.clear()
    for uid in targets:
        give(uid, kind, amount)
    if len(targets) == 1:
        what = f"карта №{int(amount)}" if kind == "card" else f"{fu(amount)} {kind}"
        try:
            await BOT.send_message(targets[0], f"🎁 Вам начислено: <b>{what}</b>")
        except Exception:
            pass
    await edit_prompt(data, f"{e('ok')} Готово: <b>{kind}</b> {fu(amount)} → "
                            f"{'всем (' + str(len(targets)) + ')' if len(targets) > 1 else targets[0]}",
                      [[B("Ещё", f"a:gv:{kind}", "💰"), BACK("a:give")]])


# ---------- сбросы ----------
def reset_user(uid):
    x("DELETE FROM user_cards WHERE uid=?", (uid,))
    x("DELETE FROM balances WHERE uid=?", (uid,))
    x("UPDATE users SET coins=?, shards=0, xp=0, xp_total=0, mined=0, active_cid=0, next_mine=0, "
      "auto_cid=0, auto_until=0 WHERE uid=?", (START_COINS, uid))


@ar.callback_query(F.data == "a:reset")
async def a_reset(ev: CallbackQuery):
    text = "🔄 <b>Сбросы</b>\n\nВыберите действие:"
    rows = [[B("Сбросить игрока (по ID)", "a:ru", "👤", "danger")],
            [B("Сбросить КД всем", "a:rcd", "⏳"), B("Курсы к базовым", "a:rall", "up")],
            [B("Сбросить ВСЕХ игроков", "a:wipe", "⚠️", "danger")],
            [BACK("a:home")]]
    await show(ev, text, rows)


@ar.callback_query(F.data == "a:rcd")
async def a_rcd(ev: CallbackQuery):
    x("UPDATE users SET next_mine=0")
    await show(ev, f"{e('ok')} КД майнинга сброшен у всех.", [[BACK("a:reset")]])


@ar.callback_query(F.data == "a:ru")
async def a_ru(ev: CallbackQuery, state: FSMContext):
    await show(ev, "👤 Отправьте ID игрока, чьи данные нужно сбросить (карты, валюты, XP, монеты → стартовые).",
               [[BACK("a:reset")]])
    await state.set_state(S.a_reset)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


@ar.message(S.a_reset, F.text)
async def a_ru_do(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    await state.clear()
    s = m.text.strip()
    if s.lstrip("-").isdigit() and get_user(int(s)):
        reset_user(int(s))
        return await edit_prompt(data, f"{e('ok')} Игрок <code>{s}</code> сброшен.", [[BACK("a:reset")]])
    await edit_prompt(data, f"{e('no')} Игрок не найден.", [[BACK("a:reset")]])


@ar.callback_query(F.data == "a:wipe")
async def a_wipe(ev: CallbackQuery):
    await show(ev, "⚠️ <b>Сбросить ВСЕХ игроков?</b>\n\nКарты, валюты, XP и монеты у всех вернутся к стартовым. "
                   "Это необратимо — сначала сделайте экспорт базы.",
               [[B("Да, сбросить всех", "a:wipe_ok", "no", "danger")], [BACK("a:reset")]])


@ar.callback_query(F.data == "a:wipe_ok")
async def a_wipe_ok(ev: CallbackQuery):
    for r in q("SELECT uid FROM users"):
        reset_user(r["uid"])
    await show(ev, f"{e('ok')} Все игроки сброшены.", [[BACK("a:reset")]])


# ---------- база данных ----------
@ar.callback_query(F.data == "a:db")
async def a_db(ev: CallbackQuery):
    await show(ev, "🗄 <b>База данных</b>\n\nЭкспорт — файл .txt со всеми данными. Импорт — загрузите такой же файл "
                   "(текущие данные будут заменены).",
               [[B("Скачать .txt", "a:dbx", "📥", "success"), B("Импортировать", "a:dbi", "📤", "danger")],
                [BACK("a:home")]])


@ar.callback_query(F.data == "a:dbx")
async def a_dbx(ev: CallbackQuery):
    raw = export_db()
    name = f"miner_db_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    await BOT.send_document(ev.message.chat.id, BufferedInputFile(raw, filename=name),
                            caption=f"🗄 Резервная копия · {len(raw) // 1024 + 1} КБ")
    await ev.answer("Файл отправлен ⬇️")


@ar.callback_query(F.data == "a:dbi")
async def a_dbi(ev: CallbackQuery, state: FSMContext):
    await show(ev, "📤 Отправьте файл .txt, полученный через экспорт. <b>Текущие данные будут заменены.</b>",
               [[BACK("a:db")]])
    await state.set_state(S.a_import)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


@ar.message(S.a_import, F.document)
async def a_dbi_do(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    await state.clear()
    try:
        buf = io.BytesIO()
        await BOT.download(m.document, destination=buf)
        import_db(buf.getvalue())
        n = q1("SELECT COUNT(*) n FROM users")["n"]
        await edit_prompt(data, f"{e('ok')} База импортирована. Игроков: <b>{n}</b>.", [[BACK("a:db")]])
    except Exception as ex:
        log.exception("import")
        await edit_prompt(data, f"{e('no')} Ошибка импорта: <code>{esc(ex)}</code>", [[BACK("a:db")]])


# ---------- рассылка ----------
@ar.callback_query(F.data == "a:bc")
async def a_bc(ev: CallbackQuery):
    await show(ev, "📢 <b>Рассылка</b>\n\nКому отправить сообщение?",
               [[B("Всем игрокам", "a:bca", "📢", "success"), B("Одному (по ID)", "a:bcu", "👤", "primary")],
                [B("Рассылки и отзыв", "a:bcl", "🗂")],
                [BACK("a:home")]])


@ar.callback_query(F.data == "a:bca")
async def a_bca(ev: CallbackQuery, state: FSMContext):
    await show(ev, "📢 Отправьте текст рассылки для <b>всех</b> (поддерживается форматирование Telegram).",
               [[BACK("a:bc")]])
    await state.set_state(S.a_bc_text)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, target="all")


@ar.callback_query(F.data == "a:bcu")
async def a_bcu(ev: CallbackQuery, state: FSMContext):
    await show(ev, "👤 Отправьте ID получателя.", [[BACK("a:bc")]])
    await state.set_state(S.a_bc_target)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


@ar.message(S.a_bc_target, F.text)
async def a_bc_target(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    s = m.text.strip()
    if not s.lstrip("-").isdigit():
        return await edit_prompt(data, f"{e('no')} Нужен числовой ID.", [[BACK("a:bc")]])
    await state.set_state(S.a_bc_text)
    await state.update_data(target=int(s))
    await edit_prompt(data, f"✉️ Получатель: <code>{s}</code>\n\nОтправьте текст сообщения.", [[BACK("a:bc")]])


@ar.message(S.a_bc_text, F.text)
async def a_bc_text(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    await state.clear()
    PENDING_BC[m.from_user.id] = (data["target"], m.html_text, m.text[:50])
    who = "всем игрокам" if data["target"] == "all" else f"<code>{data['target']}</code>"
    await edit_prompt(data, f"📢 <b>Предпросмотр</b> (кому: {who})\n\n{m.html_text}",
                      [[B("Отправить", "a:bcgo", "ok", "success"), BACK("a:bc")]])


async def _broadcast(bid, target, text, cid, mid):
    uids = [r["uid"] for r in q("SELECT uid FROM users")] if target == "all" else [target]
    sent = failed = 0
    for uid in uids:
        try:
            msg = await BOT.send_message(uid, text)
            x("INSERT OR REPLACE INTO bc_msgs(bid,uid,mid) VALUES(?,?,?)", (bid, uid, msg.message_id))
            sent += 1
        except TelegramRetryAfter as ex:
            await asyncio.sleep(ex.retry_after + 1)
            try:
                msg = await BOT.send_message(uid, text)
                x("INSERT OR REPLACE INTO bc_msgs(bid,uid,mid) VALUES(?,?,?)", (bid, uid, msg.message_id))
                sent += 1
            except Exception:
                failed += 1
        except (TelegramForbiddenError, TelegramBadRequest):
            failed += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)
    x("UPDATE broadcasts SET sent=? WHERE bid=?", (sent, bid))
    await edit_prompt({"cid": cid, "mid": mid},
                      f"{e('ok')} Рассылка #{bid} завершена\n\nДоставлено: <b>{sent}</b> · ошибок: <b>{failed}</b>",
                      [[B("Отозвать эту рассылку", f"a:bcrc:{bid}", "no", "danger")], [BACK("a:bc")]])


@ar.callback_query(F.data == "a:bcgo")
async def a_bcgo(ev: CallbackQuery):
    item = PENDING_BC.pop(ev.from_user.id, None)
    if not item:
        return await alert(ev, "Сообщение не найдено, начните заново")
    target, html_text, title = item
    bid = x("INSERT INTO broadcasts(created,title,sent,revoked) VALUES(?,?,0,0)",
            (int(time.time()), title)).lastrowid
    await show(ev, "⏳ Рассылка запущена…", None)
    asyncio.create_task(_broadcast(bid, target, html_text, ev.message.chat.id, ev.message.message_id))


@ar.callback_query(F.data == "a:bcl")
async def a_bcl(ev: CallbackQuery):
    bs = q("SELECT * FROM broadcasts ORDER BY bid DESC LIMIT 10")
    if not bs:
        return await show(ev, "🗂 Рассылок пока не было.", [[BACK("a:bc")]])
    lines = ["🗂 <b>Рассылки</b> (последние 10)\n"]
    rows = []
    for b in bs:
        st = "отозвана" if b["revoked"] else "активна"
        lines.append(f"#{b['bid']} · {ts_str(b['created'])} · доставлено {b['sent']} · {st}\n"
                     f"   «{esc(b['title'])}…»")
        if not b["revoked"]:
            rows.append([B(f"Отозвать #{b['bid']}", f"a:bcrc:{b['bid']}", "no", "danger")])
    rows.append([BACK("a:home")])
    await show(ev, "\n".join(lines), rows)


@ar.callback_query(F.data.startswith("a:bcrc:"))
async def a_bcrc(ev: CallbackQuery):
    bid = int(ev.data.split(":")[2])
    b = q1("SELECT * FROM broadcasts WHERE bid=?", (bid,))
    if not b:
        return await alert(ev, "Рассылка не найдена")
    if b["revoked"]:
        return await alert(ev, "Эта рассылка уже отозвана")
    await show(ev, f"⚠️ <b>Отозвать рассылку #{bid}?</b>\n\nСообщения будут удалены у получателей. "
                   f"Telegram позволяет удалять сообщения бота в течение 48 часов.",
               [[B("Да, отозвать", f"a:bcrok:{bid}", "no", "danger"), BACK("a:bcl")]])


async def _revoke(bid, cid, mid):
    rows = q("SELECT uid, mid FROM bc_msgs WHERE bid=?", (bid,))
    ok_n = fail_n = 0
    for r in rows:
        try:
            await BOT.delete_message(r["uid"], r["mid"])
            ok_n += 1
        except TelegramRetryAfter as ex:
            await asyncio.sleep(ex.retry_after + 1)
            try:
                await BOT.delete_message(r["uid"], r["mid"])
                ok_n += 1
            except Exception:
                fail_n += 1
        except Exception:
            fail_n += 1
        await asyncio.sleep(0.04)
    x("UPDATE broadcasts SET revoked=1 WHERE bid=?", (bid,))
    x("DELETE FROM bc_msgs WHERE bid=?", (bid,))
    await edit_prompt({"cid": cid, "mid": mid},
                      f"{e('ok')} Рассылка #{bid} отозвана\n\nУдалено: <b>{ok_n}</b> · не удалось: <b>{fail_n}</b>",
                      [[BACK("a:bcl")]])


@ar.callback_query(F.data.startswith("a:bcrok:"))
async def a_bcrok(ev: CallbackQuery):
    bid = int(ev.data.split(":")[2])
    b = q1("SELECT * FROM broadcasts WHERE bid=?", (bid,))
    if not b or b["revoked"]:
        return await alert(ev, "Эта рассылка уже отозвана")
    await show(ev, f"⏳ Отзываю рассылку #{bid}…", None)
    asyncio.create_task(_revoke(bid, ev.message.chat.id, ev.message.message_id))


@ar.callback_query(F.data == "a:ub")
async def a_ub(ev: CallbackQuery):
    rs = q("SELECT uid, created FROM unban_requests WHERE status='pending' ORDER BY created LIMIT 10")
    if not rs:
        return await show(ev, "🚫 <b>Заявки на разбан</b>\n\nНовых заявок нет.", [[BACK("a:home")]])
    lines = ["🚫 <b>Заявки на разбан</b>\n"]
    rows = []
    for r in rs:
        lines.append(f"<code>{r['uid']}</code> · {ts_str(r['created'])}")
        rows.append([B("Разбанить", f"ub:ok:{r['uid']}", "ok", "success"),
                     B("Отклонить", f"ub:no:{r['uid']}", "no", "danger")])
    rows.append([BACK("a:home")])
    await show(ev, "\n".join(lines), rows)


# ---------- промокоды (админ) ----------
@ar.callback_query(F.data == "a:promo")
async def a_promo(ev: CallbackQuery):
    ps = q("SELECT * FROM promos ORDER BY created DESC LIMIT 15")
    text = "🎟 <b>Промокоды</b>\n\n" + ("\n".join(
        f"<code>{p['code']}</code> — {reward_text(p['kind'], p['amount'])} · {p['uses']}/{p['max_uses'] or '∞'}"
        for p in ps) or "Пока нет ни одного.")
    await show(ev, text, [[B("Создать", "a:pn", "➕", "success"), B("Удалить", "a:pdl", "🗑", "danger")],
                          [BACK("a:home")]])


@ar.callback_query(F.data == "a:pn")
async def a_pn(ev: CallbackQuery, state: FSMContext):
    types = "coins, xp, shards, " + ", ".join(s for s, _, _ in CUR)
    await show(ev, "🎟 <b>Новый промокод</b>\n\nОтправьте: <code>КОД тип количество лимит</code>\n"
                   "Лимит активаций необязателен (0 = без лимита).\n"
                   f"Типы: {types}\n\nПример: <code>START coins 5000 100</code>", [[BACK("a:promo")]])
    await state.set_state(S.a_promo_new)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id)


@ar.message(S.a_promo_new, F.text)
async def a_pn_do(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    try:
        parts = m.text.split()
        code, kind, amount = parts[0].upper(), parts[1], float(parts[2].replace(",", "."))
        limit = int(parts[3]) if len(parts) > 3 else 0
        kind = kind.lower()
        if kind not in ("coins", "xp", "shards"):
            kind = CUR_LOWER[kind]
        if amount <= 0 or limit < 0:
            raise ValueError
    except Exception:
        return await edit_prompt(data, f"{e('no')} Неверный формат. Пример: <code>START coins 5000 100</code>",
                                 [[BACK("a:promo")]])
    await state.clear()
    x("INSERT OR REPLACE INTO promos(code,kind,amount,max_uses,uses,created) VALUES(?,?,?,?,0,?)",
      (code, kind, amount, limit, int(time.time())))
    x("DELETE FROM promo_used WHERE code=?", (code,))
    await edit_prompt(data, f"{e('ok')} Промокод <code>{esc(code)}</code> создан: {reward_text(kind, amount)} · "
                            f"лимит {limit or '∞'}", [[BACK("a:promo")]])


@ar.callback_query(F.data == "a:pdl")
async def a_pdl(ev: CallbackQuery):
    ps = q("SELECT code FROM promos ORDER BY created DESC LIMIT 20")
    if not ps:
        return await show(ev, "Промокодов нет.", [[BACK("a:promo")]])
    rows, line = [], []
    for p in ps:
        line.append(B(p["code"], f"a:pd:{p['code']}", "🗑", "danger"))
        if len(line) == 2:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([BACK("a:promo")])
    await show(ev, "🗑 Выберите промокод для удаления:", rows)


@ar.callback_query(F.data.startswith("a:pd:"))
async def a_pd(ev: CallbackQuery):
    code = ev.data.split(":", 2)[2]
    x("DELETE FROM promos WHERE code=?", (code,))
    x("DELETE FROM promo_used WHERE code=?", (code,))
    await show(ev, f"{e('ok')} Промокод <code>{esc(code)}</code> удалён.", [[BACK("a:promo")]])


# ════════════════════════════ ЗАПУСК ════════════════════════════
async def main():
    global BOT
    if not BOT_TOKEN:
        raise SystemExit("Не задан токен: переменная окружения BOT_TOKEN (или BOT_TOCEN)")
    init_db()
    BOT = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True))
    dp = Dispatcher(storage=MemoryStorage())
    dp.message.outer_middleware(Gate())
    dp.callback_query.outer_middleware(Gate())
    dp.pre_checkout_query.outer_middleware(Gate())
    dp.message.outer_middleware(Touch())
    dp.callback_query.outer_middleware(Touch())
    dp.pre_checkout_query.outer_middleware(Touch())
    dp.callback_query.outer_middleware(ClearState())
    dp.include_router(early)
    dp.include_router(ar)
    dp.include_router(router)
    asyncio.create_task(rate_loop())
    asyncio.create_task(auto_loop())
    await BOT.delete_webhook(drop_pending_updates=True)
    me = await BOT.get_me()
    log.info("Бот @%s запущен", me.username)
    await dp.start_polling(BOT, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
