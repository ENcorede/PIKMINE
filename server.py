# -*- coding: utf-8 -*-
"""
CRYPTO MINER BOT — один файл.

Требования:  pip install "aiogram>=3.13"
Запуск:      задайте переменную окружения BOT_TOKEN (или BOT_TOCEN) и выполните  python bot.py

Особенности:
 • капча при первом входе (5 попыток, при провале — бан навсегда); прошедшие её больше не видят
 • админ-команды /pause и /unpause: пауза бота для всех, кроме администрации (таймеры авто-майнинга замораживаются)
 • главное меню: таймер до следующего майнинга, обновление, автообновление по окончании КД
 • настройки: быстрый майнинг (кнопка «⛏ Майнить» сразу добывает и присылает только результат), уведомления
 • один активный майнер: КД зависят от категории (5 сек / 30 сек / 1 мин / 5 мин)
 • авто-майнинг ОДНОЙ карты на 10 / 30 / 60 минут за 100 / 300 / 600 монет; без XP; во время него ручной майнинг
   недоступен (открывается 4-м возвышением), XP при авто-майнинге — с 5-го возвышения; принудительную остановку
   нельзя возобновить; всё хранится в БД (переживает перезапуск)
 • редкие находки при майнинге (очень низкие шансы): Нефрит, Дракон, Масса, Звезда, Туманность, FORM (со средних карт)
 • улучшения до 10 уровня; возвышение до 5 раз за осколки (+20% к характеристикам и скорости за каждое)
 • осколки не выпадают из майнинга — только донат / промокоды / админ
 • меню «Бонусы»: ежедневный подарок 100 монет + серия дней (на 7-й день доп. награда)
 • меню «Прочее»: крафт карт (20 уникальных карт, 4 уровня), топ игроков, настройки
 • списки карт по 3 штуки, валют по 5 штук — со стрелками и поиском; обновление не сбрасывает страницу
 • покупка монет и осколков за ⭐ (Telegram Stars)
 • курсы обновляются раз в минуту и колеблются вокруг значения, заданного админом
 • напоминания о ежедневном бонусе, отзыв рассылок, премиум-эмодзи (с откатом на обычные)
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
PAGE_CARDS = 3                 # карт в одном сообщении списка
PAGE_CUR = 5                   # валют в одном сообщении списка
CAPTCHA_TRIES = 5              # попыток капчи до бана

# авто-майнинг
AUTO_OPTIONS = [10, 30, 60]                  # минуты
AUTO_PRICE = {10: 100, 30: 300, 60: 600}     # цена в монетах

# возвышение: до 5 раз, каждое +20% ко всем характеристикам и к скорости (КД)
RARITY_MAX = 5
ASC_COSTS = [50, 70, 100, 150, 200]          # осколков за 1-е … 5-е возвышение
ASC_BONUS = 0.20
ASC_MANUAL_TIER = 4                          # с 4-го возвышения можно майнить вручную во время авто-майнинга
ASC_XP_TIER = 5                              # с 5-го возвышения авто-майнинг даёт XP

# ежедневный бонус
BONUS_COINS = 100
BONUS_COOLDOWN = 86400
STREAK_DAY = 7                               # каждые 7 дней подряд — доп. награда
STREAK_COINS = 400

# крафт
CRAFT_CHANCE = 0.60
CRAFT_CHANCE_BOOST = 0.95
CRAFT_PAYBACK = 2200                         # минут окупаемости крафтовых карт (чем меньше, тем сильнее карты)

# (осколки, звёзды) и (монеты, звёзды)
SHARD_PACKS = [(10, 10), (50, 45), (150, 120)]
COIN_PACKS = [(1000, 15), (5000, 60), (20000, 200)]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("miner")
BOT: Bot = None
PREMIUM_BTN = True
TIMERS = {}

KB_MINE = "⛏ Майнить"         # текст кнопки быстрого майнинга внизу
PAUSE_TEXT = "⏸ Бот временно на паузе. Все процессы приостановлены, ваш прогресс сохранён. Загляните позже!"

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
    "FORM": ("5233429684674376097", "🔶"),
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
    "bonus": ("5192879906295397710", "🎁"),
    "promo": ("5377599075237502153", "🎟"),
    "help": ("5373098009640836781", "❓"),
    "home": ("5195140682590722632", "🏠"),
    "more": ("5388911048432562954", "📦"),
    "craft": ("5282952435713728185", "🛠"),
    "hourglass": ("6071317996704370355", "⏳"),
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


def fmt_long(sec):
    s = max(0, math.ceil(sec))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def trim1(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


# ════════════════════════════ КОНТЕНТ ════════════════════════════
# (символ, базовая цена, волатильность %)
CUR = [("DOGS", 0.5, 10), ("NOT", 0.9, 10), ("HMSTR", 1.5, 12), ("Gram", 2.5, 12), ("PIXFI", 4, 15),
       ("ARB", 8, 15), ("FORM", 12, 15), ("LTC", 15, 18), ("USDT", 1, 1), ("ETH", 80, 20), ("BTC", 200, 25),
       ("Нефрит", 6, 15), ("Дракон", 30, 18), ("Звезда", 300, 20), ("Масса", 400, 20), ("Туманность", 4000, 25)]
CUR_BASE = {s: b for s, b, v in CUR}
CUR_VOL = {s: v for s, b, v in CUR}
CUR_LOWER = {s.lower(): s for s, _, _ in CUR}
RARE = {"ARB", "FORM", "LTC", "USDT", "ETH", "BTC", "Нефрит", "Дракон", "Звезда", "Масса", "Туманность"}

# редкие находки при майнинге: (валюта, шанс за цикл, минимальная категория карты)
# шансы очень маленькие; FORM выпадает только на средних и более дорогих картах
DROPS = [("Нефрит", 0.004, 0), ("Дракон", 0.0008, 0), ("FORM", 0.01, 1),
         ("Масса", 0.00008, 0), ("Звезда", 0.00008, 0), ("Туманность", 0.000008, 0)]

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

# ── крафт: 4 уровня по 5 уникальных карт (всего 20). Ресурсы сгорают при любом исходе.
# cost — редкие валюты; boost — осколков за шанс 95%; cd — КД карт уровня (сек)
CRAFT_TIERS = [
    dict(name="Редкий", cost={"Нефрит": 2000, "Дракон": 800, "FORM": 2000}, boost=50, cd=30, cat=1),
    dict(name="Эпический", cost={"Дракон": 2500, "Звезда": 250, "Масса": 200, "FORM": 1500}, boost=80, cd=60, cat=2),
    dict(name="Мифический", cost={"Звезда": 800, "Масса": 900, "Туманность": 100}, boost=120, cd=60, cat=3),
    dict(name="Легендарный", cost={"Масса": 3000, "Звезда": 3000, "Туманность": 450, "Дракон": 3000},
         boost=200, cd=300, cat=3),
]
# (название, «ценность» для расчёта силы, валюта, шанс %)
CRAFT_RAW = [
    [("JDX 100", 120000, "LTC", 66), ("DRG 110", 140000, "ARB", 67), ("FRM 120", 160000, "USDT", 67),
     ("NPH 130", 180000, "ETH", 68), ("ONX 140", 200000, "PIXFI", 68)],
    [("STR 200", 500000, "ETH", 70), ("MSS 210", 560000, "LTC", 70), ("DGN 220", 620000, "ARB", 71),
     ("FRG 230", 700000, "BTC", 71), ("ECL 240", 800000, "USDT", 72)],
    [("NBL 300", 2000000, "BTC", 74), ("GLX 310", 2300000, "ETH", 75), ("QSR 320", 2600000, "BTC", 75),
     ("PLS 330", 3000000, "ETH", 76), ("VRX 340", 3400000, "BTC", 77)],
    [("ABS 400", 8000000, "BTC", 80), ("ZNT 410", 9500000, "ETH", 81), ("ORN 420", 11000000, "BTC", 82),
     ("CSM 430", 13000000, "ETH", 83), ("INF 999", 16000000, "BTC", 85)],
]

CARDS = {}


def _mk(i, n, p, s, c, ub, ul, cat, cd, payback, craft=None):
    ch = c / 100
    ev = ch + (1 - ch) * 0.3
    power = p / (payback * ev * 1.5 * CUR_BASE[s]) * (cd / 60)
    CARDS[i] = dict(id=i, name=n, price=p, sym=s, chance=ch, ub=ub,
                    g=(ul / ub) ** (1 / 8), power=round(power, 8), cat=cat, cd=cd, craft=craft)


for _i, (_n, _p, _s, _c, _ub, _ul) in enumerate(CARDS_RAW, start=1):
    _cat = next(k for k, (_, a, b) in enumerate(CATS) if a <= _i <= b)
    _mk(_i, _n, _p, _s, _c, _ub, _ul, _cat, CD_BY_CAT[_cat], 200 + 100 * (_i - 1))

_nid = len(CARDS_RAW) + 1
for _t, _group in enumerate(CRAFT_RAW):
    for _n, _v, _s, _c in _group:
        _mk(_nid, _n, _v, _s, _c, int(_v * 0.08), int(_v * 0.8), CRAFT_TIERS[_t]["cat"], CRAFT_TIERS[_t]["cd"],
            CRAFT_PAYBACK, craft=_t)
        _nid += 1


def craft_ids(t):
    return [c["id"] for c in CARDS.values() if c["craft"] == t]


def upg_cost(c, lvl):
    """Улучшение с уровня lvl на lvl+1 до 10 уровня: (монеты, XP, осколки=0)."""
    coins = int(round(c["ub"] * c["g"] ** (lvl - 1)))
    return coins, max(1, coins // 5), 0


def auto_cost(cid, minutes):
    """Стоимость авто-майнинга на minutes минут (фиксированная)."""
    return AUTO_PRICE[minutes]


def unit_range(lvl):
    return 1 + lvl // 5, 2 + lvl // 3


def card_chance(c, lvl, tier=0):
    return min(0.95, (c["chance"] + 0.03 * (lvl - 1)) * (1 + ASC_BONUS * tier))


def cpower(c, tier):
    return c["power"] * (1 + ASC_BONUS * tier)


def cd_eff(c, tier=0):
    """Реальный КД карты с учётом возвышений (+20% к скорости за каждое)."""
    return c["cd"] / (1 + ASC_BONUS * tier)


def cd_text(cid, tier=0):
    cd = cd_eff(CARDS[cid], tier)
    return f"каждые {trim1(cd / 60)} мин" if cd >= 60 else f"каждые {trim1(cd)} сек"


def rarity_name(tier):
    return "обычная" if not tier else f"✨ высшая {tier}/{RARITY_MAX} (+{int(ASC_BONUS * tier * 100)}%)"


def asc_perk(n):
    s = f"+{int(ASC_BONUS * 100)}% ко всем характеристикам и скорости"
    if n == ASC_MANUAL_TIER:
        s += "; можно майнить вручную во время авто-майнинга (сохраняется)"
    if n == ASC_XP_TIER:
        s += "; авто-майнинг начинает давать XP"
    return s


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

# миграции для уже существующих баз (каждая выполняется один раз, ошибка «колонка уже есть» игнорируется)
MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN active_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN next_mine REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN mine_msg INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN menu_open INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_until REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_next REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN fast_mine INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN fast_msg INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN notify INTEGER DEFAULT 1",
    "ALTER TABLE users ADD COLUMN last_bonus REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN streak INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN bonus_notified REAL DEFAULT 0",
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
    compensate_downtime()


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


# ── пауза и защита от простоя ──
def is_paused():
    return meta_get("paused", "0") == "1"


def compensate_downtime():
    """Если бот был выключен (сбой/перезапуск), время авто-майнинга не сгорает: сдвигаем его на время простоя."""
    if is_paused():
        return
    last = float(meta_get("alive_ts", "0") or 0)
    if not last:
        return
    off = time.time() - last
    if off > 20:
        x("UPDATE users SET auto_until=auto_until+? WHERE auto_cid>0 AND auto_until>?", (off, last))
        log.info("Простой %.0f сек: таймеры авто-майнинга сдвинуты", off)


def do_pause():
    meta_set("paused", "1")
    meta_set("pause_ts", time.time())


def do_unpause():
    """Снимает паузу и сдвигает все таймеры на длительность паузы. Возвращает длительность."""
    now = time.time()
    start = float(meta_get("pause_ts", str(now)) or now)
    delta = max(0.0, now - start)
    x("UPDATE users SET auto_until=auto_until+? WHERE auto_cid>0 AND auto_until>?", (delta, start))
    x("UPDATE users SET next_mine=next_mine+? WHERE next_mine>?", (delta, start))
    x("UPDATE users SET auto_next=auto_next+? WHERE auto_next>?", (delta, start))
    meta_set("rates_ts", now)
    meta_set("alive_ts", now)
    meta_set("paused", "0")
    for r in q("SELECT uid FROM users WHERE menu_open=1"):
        schedule_menu_update(r["uid"])
    return delta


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
    """Работает ли авто-майнинг (на своей карте) прямо сейчас."""
    return bool(u["auto_cid"]) and u["auto_until"] > time.time()


def manual_block(uid, u):
    """Текст причины, почему ручной майнинг сейчас недоступен (или None)."""
    if not auto_on(u):
        return None
    row = active_row(uid)
    if row and (row["tier"] or 0) >= ASC_MANUAL_TIER:
        return None
    return "🤖 Идёт авто-майнинг — ручной майнинг недоступен."


def all_rates():
    return {r["sym"]: (r["price"], r["prev"]) for r in q("SELECT * FROM rates")}


def rate(sym):
    r = q1("SELECT price FROM rates WHERE sym=?", (sym,))
    return r["price"] if r else CUR_BASE[sym]


def anchor_of(sym):
    r = q1("SELECT anchor FROM rates WHERE sym=?", (sym,))
    return r["anchor"] if r and r["anchor"] else CUR_BASE[sym]


def export_db():
    data = {"version": 5, "time": int(time.time()), "tables": {}}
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
            if is_paused():
                await asyncio.sleep(3)
                continue
            wait = RATE_INTERVAL - (time.time() - float(meta_get("rates_ts", "0")))
            if wait > 0:
                await asyncio.sleep(min(wait, 5))
                continue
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
    ch = card_chance(c, lvl, tier)
    ev = ch + (1 - ch) * 0.3
    per_cycle = (lo + hi) / 2 * cpower(c, tier) * (1 + bonus) * ev * rate(c["sym"])
    return per_cycle * 60 / cd_eff(c, tier)


def mine_card(uid, cid, u, auto=False):
    """Один цикл майнинга. auto=True — цикл авто-майнинга (свой таймер, XP только с 5-го возвышения)."""
    row = owned(uid, cid)
    c = CARDS[cid]
    lvl, tier = row["level"], row["tier"] or 0
    lo, hi = unit_range(lvl)
    full = random.randint(lo, hi) * cpower(c, tier) * (1 + p_bonus(u))
    ok = random.random() < card_chance(c, lvl, tier)
    got = floor4(full if ok else full * 0.3)
    xp = max(1, int(full * rate(c["sym"]) / 10))
    if auto and tier < ASC_XP_TIER:
        xp = 0
    add_bal(uid, c["sym"], got)
    drops = []
    for name, chance, mincat in DROPS:
        if c["cat"] >= mincat and random.random() < chance:
            add_bal(uid, name, 1)
            drops.append(name)
    col = "auto_next" if auto else "next_mine"
    x(f"UPDATE users SET xp=xp+?, xp_total=xp_total+?, mined=mined+1, {col}=? WHERE uid=?",
      (xp, xp, time.time() + cd_eff(c, tier), uid))
    return dict(ok=ok, got=got, xp=xp, sym=c["sym"], name=c["name"], drops=drops)


def result_block(r):
    head = (f"{e('ok')} <b>Успех!</b>" if r["ok"] else f"{e('fail')} <b>Неудача</b> — выдано 30% награды")
    s = f"{head}\n{e(r['sym'])} +<b>{fu(r['got'])}</b> {r['sym']}\n{e('xp')} +{r['xp']} XP"
    if r["drops"]:
        s += "\n🎁 Редкая находка: " + ", ".join(f"{e(d)} <b>{d}</b>" for d in r["drops"])
    return s
