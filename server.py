# -*- coding: utf-8 -*-
"""
CRYPTO MINER BOT — один файл.

Требования:  pip install "aiogram>=3.13"
Запуск:      задайте переменную окружения BOT_TOKEN (или BOT_TOCEN) и выполните  python bot.py

Особенности:
 • капча при первом входе (5 попыток, при провале — бан навсегда); прошедшие её больше не видят
 • /pause и /unpause для админов: бот и все процессы замирают (кроме администрации), таймеры сдвигаются
   на время паузы, всё хранится в БД
 • главное меню: таймер до следующего майнинга, обновление, автообновление по окончании КД
 • настройки: быстрый майнинг (нижняя кнопка «⛏ Майнить» сразу майнит и присылает результат), уведомления
 • один активный майнер: КД зависят от категории (5 сек / 30 сек / 1 мин / 5 мин)
 • авто-майнинг активной карты на 10 / 30 / 60 минут (100 / 300 / 600 монет), без опыта; во время него
   вручную майнить нельзя (до 4-го возвышения); принудительная остановка необратима
 • редкие находки при майнинге (очень редкие): FORM, Нефрит, Дракон, Масса, Звезда, Туманность
 • улучшения до 10 уровня; возвышение до 5 раз (50/70/100/150/200 осколков, +20% к характеристикам и скорости)
 • «Прочее» → «Крафт»: 20 уникальных карт с бонусами и дебаффами за редкие валюты (шанс 60%, с осколками 95%)
 • «Бонусы»: ежедневный подарок + серия, ежедневные задания, приглашение друзей, напоминания
 • «Прочее» → «Топ игроков», «Настройки»
 • списки карт по 3 штуки, валюты по 5 штук — со стрелками и поиском (страница сохраняется при обновлении)
 • покупка монет и осколков за ⭐ (Telegram Stars)
 • курсы обновляются раз в минуту и колеблются вокруг значения, заданного админом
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
FAIL_SHARE = 0.3               # доля награды при неудаче (если у карты нет своего значения)
RARITY_MAX = 5                 # сколько раз карту можно возвысить
RARITY_STEP = 0.20             # +20% ко всем характеристикам и скорости за каждое возвышение (суммируется)
ASC_COSTS = [50, 70, 100, 150, 200]   # осколков за 1-е ... 5-е возвышение
ASC_MANUAL_TIER = 4            # с этого возвышения можно майнить вручную при авто-майнинге
ASC_XP_TIER = 5                # с этого возвышения авто-майнинг приносит XP
PAGE_CARDS = 3                 # карт в одном сообщении списка
PAGE_CUR = 5                   # валют в одном сообщении списка
CAPTCHA_TRIES = 5              # попыток капчи до бана
AUTO_OPTIONS = [10, 30, 60]    # варианты длительности авто-майнинга (минуты)
AUTO_PRICE = {10: 100, 30: 300, 60: 600}   # цена авто-майнинга в монетах
DAILY_BONUS = 100              # ежедневный подарок
STREAK_DAYS = 7                # серия дней для доп. награды
STREAK_BONUS = 500
REF_BONUS = 1000               # пригласившему
REF_WELCOME = 500              # приглашённому
ALL_QUESTS_BONUS = 300         # за выполнение всех заданий дня
TZ_OFF = 3 * 3600              # «день» считается по МСК (UTC+3)
CRAFT_BASE_CHANCE = 0.60       # шанс крафта без осколков
CRAFT_BOOST_CHANCE = 0.95      # шанс крафта с осколками
CRAFT_REFUND = 0.30            # доля ресурсов, возвращаемая при неудачном крафте
# (осколки, звёзды) и (монеты, звёзды)
SHARD_PACKS = [(10, 10), (50, 45), (150, 120)]
COIN_PACKS = [(1000, 15), (5000, 60), (20000, 200)]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("miner")
BOT: Bot = None
BOT_USERNAME = ""
PREMIUM_BTN = True
PAUSED = False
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
    "other": ("5766994197705921104", "📦"),
    "craft": ("5282952435713728185", "⚗️"),
    "hg": ("6071317996704370355", "⏳"),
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
            if isinstance(emo, tuple):
                if premium:
                    kw["icon_custom_emoji_id"] = emo[0]
                else:
                    text = f"{emo[1]} {text}"
            elif emo in EM:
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


def fmt_hm(sec):
    s = max(0, int(sec))
    h, rem = divmod(s, 3600)
    return f"{h} ч {rem // 60:02d} мин"


def fmt_cd(sec):
    sec = float(sec)
    if sec >= 60:
        return f"{sec / 60:g} мин"
    return (f"{sec:.1f}".rstrip("0").rstrip(".")) + " сек"


def today():
    """Номер игрового дня (по МСК)."""
    return int((time.time() + TZ_OFF) // 86400)


def left_today():
    return (today() + 1) * 86400 - TZ_OFF - time.time()


# ════════════════════════════ КОНТЕНТ ════════════════════════════
# (символ, базовая цена, волатильность %)
CUR = [("DOGS", 0.5, 10), ("NOT", 0.9, 10), ("HMSTR", 1.5, 12), ("Gram", 2.5, 12), ("PIXFI", 4, 15),
       ("ARB", 8, 15), ("LTC", 15, 18), ("USDT", 1, 1), ("ETH", 80, 20), ("BTC", 200, 25),
       ("Нефрит", 6, 15), ("Дракон", 30, 18), ("Звезда", 300, 20), ("Масса", 400, 20), ("Туманность", 4000, 25),
       ("FORM", 12, 15)]
CUR_BASE = {s: b for s, b, v in CUR}
CUR_VOL = {s: v for s, b, v in CUR}
CUR_LOWER = {s.lower(): s for s, _, _ in CUR}
RARE = {"ARB", "LTC", "USDT", "ETH", "BTC", "Нефрит", "Дракон", "Звезда", "Масса", "Туманность"}

# редкие находки при майнинге: (валюта, шанс за цикл, минимальная категория карты: 0 — любая, 1 — средние и выше)
DROPS = [("FORM", 0.004, 1), ("Нефрит", 0.004, 0), ("Дракон", 0.0015, 0),
         ("Масса", 0.0002, 0), ("Звезда", 0.0002, 0), ("Туманность", 0.00002, 0)]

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

# ── Крафт: три рецепта, в каждом своя группа уникальных карт (всего 20) ──
# eq — условная стоимость карты (для баланса дохода), payback — окупаемость в минутах
CRAFT_TIERS = {
    1: dict(name="Малый крафт", grade="Редкие", eq=1_000_000, payback=2000, shards=50,
            cost={"Нефрит": 30000, "Дракон": 12000, "Звезда": 1200}),
    2: dict(name="Большой крафт", grade="Эпические", eq=3_200_000, payback=2400, shards=80,
            cost={"Дракон": 30000, "Звезда": 3000, "Масса": 3500}),
    3: dict(name="Легендарный крафт", grade="Легендарные", eq=8_000_000, payback=2800, shards=150,
            cost={"Звезда": 8000, "Масса": 7000, "Туманность": 700}),
}
# эффекты (fx): yield — множитель добычи, chance — прибавка к шансу успеха, xp — множитель XP,
# crit — шанс тройной добычи, gold — доля добычи, доплачиваемая монетами, drop — множитель шанса редких находок,
# fail — доля награды при неудаче (по умолчанию 0.3), nodrop — не находит редкие ресурсы
# (тир, id, название, валюта, шанс %, КД сек, эффекты)
CRAFT_RAW = [
    (1, 101, "Кварцевый бур", "PIXFI", 64, 20, {"yield": 1.20, "xp": 0.75}),
    (1, 102, "Ржавый реактор", "ETH", 62, 40, {"yield": 1.35, "chance": -0.10}),
    (1, 103, "Турбо-чип", "ARB", 60, 8, {"yield": 0.85, "chance": 0.06}),
    (1, 104, "Золотая жила", "LTC", 62, 30, {"gold": 0.15, "fail": 0.15}),
    (1, 105, "Лунный ускоритель", "USDT", 65, 15, {"crit": 0.08, "chance": -0.05}),
    (1, 106, "Старая шахта", "ETH", 60, 60, {"xp": 1.40, "yield": 0.90}),
    (1, 107, "Искатель", "ARB", 62, 25, {"drop": 2.0, "yield": 0.80}),
    (1, 108, "Стальной краб", "LTC", 66, 12, {"fail": 0.60, "yield": 0.90}),
    (2, 109, "Грозовой майнер", "BTC", 66, 30, {"yield": 1.25, "chance": -0.08, "xp": 0.85}),
    (2, 110, "Эфирный купол", "ETH", 68, 20, {"crit": 0.12, "yield": 0.90}),
    (2, 111, "Тёмная материя", "BTC", 64, 60, {"yield": 1.50, "fail": 0.10, "nodrop": True}),
    (2, 112, "Алхимик", "ETH", 66, 45, {"gold": 0.25, "yield": 0.80}),
    (2, 113, "Солнечная ферма", "USDT", 70, 10, {"chance": 0.10, "yield": 0.75, "xp": 1.30}),
    (2, 114, "Чёрная дыра", "BTC", 60, 90, {"yield": 1.70, "chance": -0.15}),
    (2, 115, "Кладоискатель", "ETH", 66, 40, {"drop": 3.0, "yield": 0.75, "xp": 0.80}),
    (2, 116, "Квантовый скакун", "BTC", 70, 5, {"crit": 0.05, "yield": 0.65, "chance": 0.08}),
    (3, 117, "Корона титана", "BTC", 70, 30, {"yield": 1.40, "xp": 1.40, "chance": -0.10, "nodrop": True}),
    (3, 118, "Сердце звезды", "Звезда", 62, 45, {"yield": 1.25, "chance": -0.20, "crit": 0.15}),
    (3, 119, "Туманный жнец", "Туманность", 60, 120, {"yield": 1.30, "chance": -0.25, "fail": 0.0}),
    (3, 120, "Дух дракона", "Дракон", 66, 30, {"drop": 4.0, "gold": 0.30, "yield": 0.70}),
]

CARDS = {}
for _i, (_n, _p, _s, _c, _ub, _ul) in enumerate(CARDS_RAW, start=1):
    _ch = _c / 100
    _ev = _ch + (1 - _ch) * FAIL_SHARE
    _cat = next(k for k, (_, a, b) in enumerate(CATS) if a <= _i <= b)
    _payback = 200 + 100 * (_i - 1)   # минут окупаемости на Lv1 при непрерывном майнинге
    _power = _p / (_payback * _ev * 1.5 * CUR_BASE[_s]) * (CD_BY_CAT[_cat] / 60)
    CARDS[_i] = dict(id=_i, name=_n, price=_p, sym=_s, chance=_ch, ub=_ub,
                     g=(_ul / _ub) ** (1 / 8), power=round(_power, 8), legend=_i >= 27,
                     cat=_cat, cd=CD_BY_CAT[_cat], craft=False, grade=0, fx={},
                     syms=[_s], pw={_s: round(_power, 8)}, shop=True, shop_cat=_cat, emoji=None)

for _t, _id, _n, _s, _c, _cd, _fx in CRAFT_RAW:
    _cfg = CRAFT_TIERS[_t]
    _ch = _c / 100
    _ev = _ch + (1 - _ch) * FAIL_SHARE
    _power = _cfg["eq"] / (_cfg["payback"] * _ev * 1.5 * CUR_BASE[_s]) * (_cd / 60)
    CARDS[_id] = dict(id=_id, name=_n, price=_cfg["eq"], sym=_s, chance=_ch, ub=int(_cfg["eq"] * 0.11),
                      g=10 ** (1 / 8), power=round(_power, 8), legend=(_t == 3), cat=4, cd=_cd,
                      craft=True, grade=_t, fx=dict(_fx),
                      syms=[_s], pw={_s: round(_power, 8)}, shop=False, shop_cat=None, emoji=None)
SHOP_CARDS = len(CARDS_RAW)


def fx_lines(fx):
    """Список (хорошо ли, текст) для бонусов и дебаффов карты."""
    out = []
    v = fx.get("yield")
    if v and v != 1:
        out.append((v > 1, f"{'+' if v > 1 else '−'}{abs(round((v - 1) * 100))}% к добыче"))
    v = fx.get("chance")
    if v:
        out.append((v > 0, f"{'+' if v > 0 else '−'}{abs(round(v * 100))}% к шансу успеха"))
    v = fx.get("xp")
    if v and v != 1:
        out.append((v > 1, f"{'+' if v > 1 else '−'}{abs(round((v - 1) * 100))}% к опыту"))
    v = fx.get("crit")
    if v:
        out.append((True, f"{round(v * 100)}% шанс тройной добычи"))
    v = fx.get("gold")
    if v:
        out.append((True, f"+{round(v * 100)}% добычи монетами"))
    v = fx.get("drop")
    if v and v != 1:
        out.append((v > 1, f"редкие находки ×{v:g}"))
    v = fx.get("fail")
    if v is not None and v != FAIL_SHARE:
        out.append((v > FAIL_SHARE, f"при неудаче {round(v * 100)}% награды (вместо {round(FAIL_SHARE * 100)}%)"))
    if fx.get("nodrop"):
        out.append((False, "не находит редкие ресурсы"))
    return out


def fx_block(fx):
    return "\n".join(("➕ " if good else "➖ ") + txt for good, txt in fx_lines(fx))


def tier_mult(tier):
    """Множитель характеристик и скорости: +20% за каждое возвышение (суммируется)."""
    return 1 + RARITY_STEP * tier


def upg_cost(c, lvl):
    """Улучшение с уровня lvl на lvl+1 до 10 уровня: (монеты, XP, осколки=0)."""
    coins = int(round(c["ub"] * c["g"] ** (lvl - 1)))
    return coins, max(1, coins // 5), 0


def asc_cost(tier):
    """Стоимость следующего возвышения для карты с tier возвышениями."""
    return ASC_COSTS[min(tier, len(ASC_COSTS) - 1)]


def auto_cost(cid, minutes):
    """Стоимость авто-майнинга: 10 мин — 100, 30 мин — 300, 1 час — 600 монет."""
    return AUTO_PRICE[minutes]


def unit_range(lvl):
    return 1 + lvl // 5, 2 + lvl // 3


def card_chance(c, lvl):
    return min(0.95, max(0.05, c["chance"] + 0.03 * (lvl - 1) + c["fx"].get("chance", 0)))


def cpower(c, tier, sym=None):
    return c["pw"][sym or c["sym"]] * tier_mult(tier)


def card_cd(c, tier=0):
    """КД карты с учётом возвышений (быстрее на 20% за каждое, суммируется)."""
    return max(1.0, c["cd"] / tier_mult(tier))


def cd_text(cid, tier=0):
    return "каждые " + fmt_cd(card_cd(CARDS[cid], tier))


def rarity_name(tier):
    return "обычная" if not tier else f"✨ высшая {tier}/{RARITY_MAX} (+{int(RARITY_STEP * tier * 100)}%)"


def lvl_need(n):
    return int(60 * (n - 1) ** 1.7)


def acc_level(xp_total):
    n = 1
    while lvl_need(n + 1) <= xp_total:
        n += 1
    return n


def p_bonus(u):
    return 0.05 * (acc_level(u["xp_total"]) // 10)


# ── задания дня ──
QUEST_DEFS = {
    "mine": ("Совершить циклов майнинга", 15, 300),
    "sell": ("Продать валюты на сумму (монет)", 3000, 300),
    "buy": ("Купить валюты на сумму (монет)", 2000, 250),
    "upg": ("Улучшить карту (раз)", 1, 500),
}


def quests_of(day):
    return random.Random(day).sample(sorted(QUEST_DEFS), 3)


# ════════════════════════════ БАЗА ДАННЫХ ════════════════════════════
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row
TABLES = ["users", "user_cards", "balances", "rates", "promos", "promo_used", "meta",
          "broadcasts", "bc_msgs", "captcha", "unban_requests", "quests",
          "custom_cards", "seasons", "sp_users", "sp_claims"]

# миграции для уже существующих баз
MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN active_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN next_mine REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN mine_msg INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN menu_open INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_cid INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_until REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN auto_next REAL DEFAULT 0",
    "ALTER TABLE users ADD COLUMN fast INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN fast_msg INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN notify INTEGER DEFAULT 1",
    "ALTER TABLE users ADD COLUMN bonus_day INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN bonus_streak INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN remind_day INTEGER DEFAULT 0",
    "ALTER TABLE users ADD COLUMN refs INTEGER DEFAULT 0",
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
    CREATE TABLE IF NOT EXISTS quests(uid INTEGER, day INTEGER, qid TEXT, progress INTEGER DEFAULT 0,
        claimed INTEGER DEFAULT 0, PRIMARY KEY(uid, day, qid));
    CREATE TABLE IF NOT EXISTS custom_cards(id INTEGER PRIMARY KEY, data TEXT);
    CREATE TABLE IF NOT EXISTS seasons(sid INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, t_start REAL, t_end REAL,
        status TEXT DEFAULT 'active', cfg TEXT);
    CREATE TABLE IF NOT EXISTS sp_users(sid INTEGER, uid INTEGER, points INTEGER DEFAULT 0, premium INTEGER DEFAULT 0,
        PRIMARY KEY(sid, uid));
    CREATE TABLE IF NOT EXISTS sp_claims(sid INTEGER, uid INTEGER, level INTEGER, track TEXT,
        PRIMARY KEY(sid, uid, level, track));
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
    # чистим старые задания
    db.execute("DELETE FROM quests WHERE day<?", (today() - 3,))
    db.commit()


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


def auto_active(u):
    """Оплаченное время авто-майнинга ещё не вышло."""
    return bool(u["auto_cid"]) and u["auto_until"] > time.time()


def auto_on(u):
    """Работает ли авто-майнинг активной карты прямо сейчас."""
    return auto_active(u) and u["auto_cid"] == u["active_cid"]


def manual_blocked(u):
    """Идёт авто-майнинг, а у активной карты меньше 4 возвышений — вручную майнить нельзя."""
    if not auto_on(u):
        return False
    row = owned(u["uid"], u["active_cid"])
    return not row or (row["tier"] or 0) < ASC_MANUAL_TIER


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


# ════════════════════════════ ПАУЗА ════════════════════════════
def do_pause():
    global PAUSED
    meta_set("paused_at", time.time())
    meta_set("paused", "1")
    PAUSED = True


def do_unpause():
    """Снимает паузу и сдвигает все таймеры (КД, авто-майнинг, курсы) на время простоя. Возвращает секунды паузы."""
    global PAUSED
    at = float(meta_get("paused_at", "0") or 0)
    delta = max(0.0, time.time() - at) if at else 0.0
    if delta > 0:
        x("UPDATE users SET next_mine=next_mine+? WHERE next_mine>?", (delta, at))
        x("UPDATE users SET auto_next=auto_next+? WHERE auto_next>?", (delta, at))
        x("UPDATE users SET auto_until=auto_until+? WHERE auto_cid>0 AND auto_until>?", (delta, at))
        ts = meta_get("rates_ts")
        if ts:
            meta_set("rates_ts", float(ts) + delta)
        x("UPDATE seasons SET t_end=t_end+? WHERE t_end>?", (delta, at))
        season_invalidate()
    meta_set("paused", "0")
    meta_set("paused_at", "0")
    meta_set("hb", time.time())
    PAUSED = False
    return delta


def recover_downtime():
    """Если бот был выключен (не на паузе), оплаченное время авто-майнинга не сгорает."""
    hb = meta_get("hb")
    if not hb or PAUSED:
        return
    hb = float(hb)
    down = time.time() - hb
    if down > 30:
        n = x("UPDATE users SET auto_until=auto_until+? WHERE auto_cid>0 AND auto_until>?", (down, hb)).rowcount
        log.info("Простой %.0f сек: авто-майнинг продлён у %s игроков", down, n)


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
            if PAUSED:
                await asyncio.sleep(2)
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


# ════════════════════════════ ЗАДАНИЯ ════════════════════════════
def qprog(uid, qid, n=1):
    """Прогресс задания дня (если оно сегодня активно)."""
    day = today()
    if qid not in quests_of(day):
        return
    goal = QUEST_DEFS[qid][1]
    x("INSERT OR IGNORE INTO quests(uid,day,qid,progress,claimed) VALUES(?,?,?,0,0)", (uid, day, qid))
    x("UPDATE quests SET progress=MIN(?, progress+?) WHERE uid=? AND day=? AND qid=? AND claimed=0",
      (goal, int(n), uid, day, qid))


# ════════════════════════════ МАЙНИНГ ════════════════════════════
def card_income(c, lvl, tier, bonus):
    """Доход в минуту при непрерывном майнинге (с учётом особенностей карты)."""
    fx = c["fx"]
    lo, hi = unit_range(lvl)
    ch = card_chance(c, lvl)
    ev = ch * (1 + 2 * fx.get("crit", 0)) + (1 - ch) * fx.get("fail", FAIL_SHARE)
    val = sum(cpower(c, tier, sy) * rate(sy) for sy in c["syms"])
    per_cycle = (lo + hi) / 2 * (1 + bonus) * fx.get("yield", 1.0) * ev * val * (1 + fx.get("gold", 0))
    return per_cycle * 60 / card_cd(c, tier)


def mine_card(uid, cid, u, auto=False):
    """Один цикл майнинга. auto=True — цикл авто-майнинга (без XP, пока нет 5-го возвышения)."""
    row = owned(uid, cid)
    c = CARDS[cid]
    fx = c["fx"]
    lvl, tier = row["level"], row["tier"] or 0
    lo, hi = unit_range(lvl)
    base = random.randint(lo, hi) * (1 + p_bonus(u)) * fx.get("yield", 1.0)
    ok = random.random() < card_chance(c, lvl)
    crit = bool(ok and random.random() < fx.get("crit", 0))
    mult = 3 if crit else 1
    part = 1 if ok else fx.get("fail", FAIL_SHARE)
    gots, value, gold = [], 0.0, 0
    for sy in c["syms"]:
        full = base * cpower(c, tier, sy) * mult
        got = floor4(full * part)
        price = rate(sy)
        gots.append((sy, got))
        value += full * price
        gold += int(got * price * fx.get("gold", 0))
        add_bal(uid, sy, got)
    if auto and tier < ASC_XP_TIER:
        xp = 0
    else:
        xp = max(1, int(value / 10 * fx.get("xp", 1.0)))
    drops = []
    if not fx.get("nodrop"):
        dm = fx.get("drop", 1.0)
        for name, chance, min_cat in DROPS:
            if c["cat"] >= min_cat and random.random() < chance * dm:
                add_bal(uid, name, 1)
                drops.append(name)
    col = "auto_next" if auto else "next_mine"
    x(f"UPDATE users SET xp=xp+?, xp_total=xp_total+?, coins=coins+?, mined=mined+1, {col}=? WHERE uid=?",
      (xp, xp, gold, time.time() + card_cd(c, tier), uid))
    if not auto:
        qprog(uid, "mine", 1)
    bp = 0
    se = get_season()
    if se:
        bp = _rr(card_points(se["cfg"], cid, auto, tier))
        if bp:
            add_bp(uid, se["sid"], bp)
    return dict(ok=ok, got=gots[0][1], gots=gots, xp=xp, gold=gold, crit=crit, sym=c["syms"][0],
                name=c["name"], drops=drops, bp=bp)


def result_block(r):
    head = (f"{e('ok')} <b>Успех!</b>" if r["ok"] else f"{e('fail')} <b>Неудача</b> — часть награды выдана")
    s = f"{head}\n" + "\n".join(f"{e(sy)} +<b>{fu(g)}</b> {sy}" for sy, g in r["gots"])
    if r.get("crit"):
        s += "\n💥 <b>Крит!</b> Тройная добыча"
    if r.get("gold"):
        s += f"\n{e('coin')} +{num(r['gold'])} монет (бонус карты)"
    if r["xp"]:
        s += f"\n{e('xp')} +{r['xp']} XP"
    if r["drops"]:
        s += "\n🎁 Редкая находка: " + ", ".join(f"{e(d)} <b>{d}</b>" for d in r["drops"])
    if r.get("bp"):
        se = get_season()
        if se:
            s += f"\n{bp_icon(se['cfg'])} +{r['bp']} {esc(se['cfg']['bpname'])}"
    return s


def active_line(uid):
    row = active_row(uid)
    if not row:
        return f"{e('miner')} Активная карта: <b>не выбрана</b>"
    c = CARDS[row["card_id"]]
    return (f"{e('miner')} <b>{c['name']}</b> · Lv{row['level']} · "
            f"{syms_short(c)} · {cd_text(c['id'], row['tier'] or 0)}")


def mining_text(uid, result=None):
    """Текст и кнопки отдельного окна майнинга."""
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return (f"{e('miner')} <b>Нет активной карты</b>\n\nВыберите карту в «Мои карты».",
                [[B("Мои карты", "ol:c:0", "miner", "primary"), B("Меню", "menu_new", "home")]])
    now = time.time()
    left = u["next_mine"] - now
    blocked = manual_blocked(u)
    if blocked:
        status = "🤖 <b>Идёт авто-майнинг</b> — вручную майнить нельзя."
    elif left > 0:
        status = f"{e('hg')} До следующего майнинга: <b>{math.ceil(left)} сек.</b>"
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
    btns = []
    if not blocked:
        if left > 0:
            btns.append(B(f"Пропустить КД за {SKIP_STARS} ⭐", "skip", "⭐", "primary"))
        else:
            btns.append(B("Майнить", "md", "pick", "success"))
    btns.append(B("Обновить", "mref", "🔄"))
    rows = [btns, [B("Авто-майнинг", "auto", "miner"), B("Меню", "menu_new", "home")]]
    return "\n\n".join(parts), rows


async def send_mining(uid, chat_id):
    """Открывает новое окно майнинга (старое окно майнинга удаляется)."""
    old = q1("SELECT mine_msg FROM users WHERE uid=?", (uid,))
    if old and old["mine_msg"]:
        await del_msg(chat_id, old["mine_msg"])
    text, rows = mining_text(uid)
    sent = await _fb(lambda p: BOT.send_message(chat_id, text, reply_markup=render(rows, p)))
    x("UPDATE users SET mine_msg=? WHERE uid=?", (sent.message_id, uid))


async def fast_mine(uid, chat_id):
    """Быстрый майнинг: один клик по нижней кнопке — сразу результат, без окон и кнопок."""
    u = get_user(uid)
    cid = u["active_cid"]
    row = owned(uid, cid) if cid else None
    if not row:
        text = (f"{e('miner')} <b>Нет активной карты.</b>\nВыберите её в «Мои карты» (команда /menu).")
    elif manual_blocked(u):
        text = (f"🤖 Идёт авто-майнинг — вручную майнить нельзя.\n"
                f"Осталось: <b>{fmt_left(u['auto_until'] - time.time())}</b>")
    else:
        left = u["next_mine"] - time.time()
        if left > 0:
            text = f"{e('hg')} Карта перезаряжается: ещё <b>{math.ceil(left)} сек.</b>"
        else:
            c = CARDS[cid]
            lv0 = acc_level(u["xp_total"])
            r = mine_card(uid, cid, u)
            lv1 = acc_level(get_user(uid)["xp_total"])
            text = f"<b>{c['name']}</b>\n{result_block(r)}"
            if lv1 > lv0:
                text += f"\n🎉 Новый уровень аккаунта: <b>{lv1}</b>!"
            text += f"\n{e('hg')} Следующий через {fmt_cd(card_cd(c, row['tier'] or 0))}"
            schedule_menu_update(uid)
    if u["fast_msg"]:
        await del_msg(chat_id, u["fast_msg"])
    sent = await BOT.send_message(chat_id, text)
    x("UPDATE users SET fast_msg=? WHERE uid=?", (sent.message_id, uid))


# ════════════════════════════ ЭКРАНЫ: ИГРОК ════════════════════════════
def cd_line(uid):
    u = get_user(uid)
    if not u["active_cid"]:
        return ""
    if auto_on(u):
        return f"🤖 Авто-майнинг: <b>{fmt_left(u['auto_until'] - time.time())}</b>"
    left = u["next_mine"] - time.time()
    if left > 0:
        return f"{e('hg')} До следующего майнинга: <b>{fmt_left(left)}</b>"
    return f"{e('ok')} Готово к майнингу"


def main_menu(uid):
    u = get_user(uid)
    lvl = acc_level(u["xp_total"])
    gift = f"\n{e('bonus')} <b>Ежедневный подарок ждёт вас!</b>" if u["bonus_day"] != today() else ""
    text = (f"{e('miner')} <b>Crypto Miner</b>\n\n"
            f"Привет, <b>{esc(u['name'])}</b>!\n\n"
            f"{e('coin')} Монеты: <b>{num(u['coins'])}</b>\n"
            f"{e('shard')} Осколки: <b>{num(u['shards'])}</b>\n"
            f"{e('xp')} XP: <b>{num(u['xp'])}</b> · уровень: <b>{lvl}</b>\n\n"
            f"{active_line(uid)}\n{cd_line(uid)}{gift}{season_line()}")
    rows = [[B("Майнить", "mine", "pick", "success"), B("Мои карты", "ol:c:0", "miner", "success")],
            [B("Магазин", "shop", "coin", "primary"), B("Крафт", "craft", "craft", "primary")],
            [B("Профиль", "profile", "xp", "primary"), B("Инвентарь", "inv", "inv", "primary")],
            [B("Бонусы", "bonus", "bonus", "success"), B("Донат", "don", "shard", "success")],
            [B("Промокод", "promo", "promo", "primary"), B("Помощь", "help", "help", "primary")],
            [B("Лидерборд", "top", "🏆")],
            [B("Другое", "oth", "other")]]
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
    """Авто-майнинг: карта майнит сама, пока не выйдет оплаченное время. Данные — в БД, на паузе стоит."""
    while True:
        try:
            if PAUSED:
                await asyncio.sleep(2)
                continue
            now = time.time()
            for r in q("SELECT uid, auto_cid, auto_until, auto_next FROM users WHERE auto_cid>0"):
                uid, cid = r["uid"], r["auto_cid"]
                if r["auto_until"] <= now or not owned(uid, cid):
                    x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
                    if get_user(uid)["notify"]:
                        try:
                            await BOT.send_message(
                                uid, f"⏹ Авто-майнинг карты <b>{CARDS[cid]['name']}</b> остановлен — время вышло.\n"
                                     f"Запустите его снова, чтобы карта продолжила работу.",
                                reply_markup=render([[B("Авто-майнинг", "auto", "miner", "primary")]]))
                        except Exception:
                            pass
                    schedule_menu_update(uid)
                    continue
                if r["auto_next"] <= now:
                    res = mine_card(uid, cid, get_user(uid), auto=True)
                    if res["drops"] and get_user(uid)["notify"]:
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


async def heartbeat_loop():
    """Раз в 15 секунд пишет в БД «пульс» — по нему после перезапуска понятно, сколько бот простоял."""
    while True:
        try:
            if not PAUSED:
                meta_set("hb", time.time())
        except Exception:
            log.exception("heartbeat")
        await asyncio.sleep(15)


async def remind_loop():
    """Раз в день (с 12 до 21 по МСК) напоминает про неполученный подарок тем, кто давно не заходил."""
    while True:
        try:
            await asyncio.sleep(600)
            if PAUSED:
                continue
            hour = int(((time.time() + TZ_OFF) // 3600) % 24)
            if not 12 <= hour < 21:
                continue
            td, now = today(), time.time()
            rows = q("SELECT uid FROM users WHERE notify=1 AND bonus_day<? AND remind_day<? AND last_seen<? "
                     "AND last_seen>? AND joined<?", (td, td, now - 2 * 3600, now - 30 * 86400, now - 12 * 3600))
            for r in rows:
                uid = r["uid"]
                x("UPDATE users SET remind_day=? WHERE uid=?", (td, uid))
                try:
                    await _fb(lambda p, u_=uid: BOT.send_message(
                        u_, f"{e('bonus')} <b>Ваш ежедневный подарок ждёт!</b>\n\nЗаберите монеты и загляните в задания дня.",
                        reply_markup=render([[B("Забрать подарок", "bonus", "bonus", "success")]], p)))
                except TelegramForbiddenError:
                    x("UPDATE users SET notify=0 WHERE uid=?", (uid,))
                except Exception:
                    pass
                await asyncio.sleep(0.05)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("remind_loop")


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
    prices = "\n".join(f"{m} мин — {e('coin')} {AUTO_PRICE[m]}" if m < 60 else f"1 ч — {e('coin')} {AUTO_PRICE[m]}"
                       for m in AUTO_OPTIONS)
    lines = [f"{e('miner')} <b>Авто-майнинг</b>", active_line(uid), "", status, "",
             f"<blockquote>{prices}</blockquote>",
             f"{e('coin')} Баланс: <b>{num(u['coins'])}</b>", "",
             "• Работает только на одной карте.",
             f"• Пока он идёт, вручную майнить нельзя (с {ASC_MANUAL_TIER}-го возвышения карты — можно).",
             f"• Опыт за авто-майнинг не начисляется (с {ASC_XP_TIER}-го возвышения — начисляется).",
             "• Время можно продлевать.",
             "⚠️ <b>Если остановить авто-майнинг принудительно, возобновить его будет нельзя — "
             "оставшееся время сгорит.</b>"]
    text = "\n".join(lines)
    if notice:
        text = notice + "\n\n" + text
    word = {10: "10 мин", 30: "30 мин", 60: "1 ч"}
    rows = [[B(f"{word[m]} · {AUTO_PRICE[m]}", f"aset:{m}", "coin") for m in AUTO_OPTIONS]]
    if on:
        rows.append([B("Остановить", "aoff", "no", "danger")])
    rows.append([B("Обновить", "auto", "🔄", "primary"), BACK("mref")])
    return text, rows


def auto_off_screen(uid):
    u = get_user(uid)
    left = max(0, u["auto_until"] - time.time())
    text = (f"⚠️ <b>Остановить авто-майнинг?</b>\n\n"
            f"Осталось времени: <b>{fmt_left(left)}</b>\n\n"
            f"<b>После принудительной остановки возобновить авто-майнинг будет нельзя</b> — "
            f"оставшееся время сгорит, и вам придётся оплатить новый запуск.")
    return text, [[B("Да, остановить", "aoffy", "no", "danger"), B("Отмена", "auto", "back", "primary")]]


def profile_screen(uid):
    u = get_user(uid)
    lvl = acc_level(u["xp_total"])
    nxt = lvl_need(lvl + 1)
    cnt = q1("SELECT COUNT(*) n FROM user_cards WHERE uid=?", (uid,))["n"]
    streak = u["bonus_streak"] if u["bonus_day"] in (today(), today() - 1) else 0
    text = (f"{e('xp')} <b>Профиль</b>\n\n"
            f"Игрок: <b>{esc(u['name'])}</b>  <code>{uid}</code>\n"
            f"Уровень аккаунта: <b>{lvl}</b> · до следующего: {num(max(0, nxt - u['xp_total']))} XP\n"
            f"Бонус к добыче: <b>+{int(p_bonus(u) * 100)}%</b> (+5% за каждые 10 уровней)\n\n"
            f"{e('coin')} Монеты: <b>{num(u['coins'])}</b>\n"
            f"{e('xp')} XP: <b>{num(u['xp'])}</b> (всего заработано {num(u['xp_total'])})\n"
            f"{e('shard')} Осколки: <b>{num(u['shards'])}</b>\n"
            f"{e('miner')} Карт: <b>{cnt}/{len(CARDS)}</b>\n"
            f"{e('pick')} Циклов майнинга: <b>{num(u['mined'])}</b>\n"
            f"{e('bonus')} Серия подарков: <b>{streak}</b> дн. · друзей приглашено: <b>{u['refs']}</b>\n"
            f"{active_line(uid)}\n"
            f"В игре с: {ts_str(u['joined'])}")
    return text, [[BACK("menu")]]


HELP_TEXT = (f"{e('help')} <b>Помощь</b>\n\n"
             f"<b>Майнинг.</b> Выберите карту в «Мои карты» — она станет активной. "
             f"Нажмите «Майнить», когда карта готова. Нижняя кнопка делает то же самое; "
             f"в «Прочее → Настройки» можно включить <b>быстрый майнинг</b> — кнопка майнит сразу и присылает результат.\n\n"
             f"<b>Авто-майнинг.</b> Карта майнит сама: 10 мин — 100, 30 мин — 300, 1 ч — 600 монет. Без опыта; "
             f"вручную майнить в это время нельзя. Принудительная остановка необратима.\n\n"
             f"<b>Улучшения.</b> До 10 уровня — за монеты и XP. <b>Возвышение</b> (до {RARITY_MAX} раз) — за осколки: "
             f"+20% к характеристикам и скорости. 4-е даёт ручной майнинг при авто-майнинге, 5-е — XP от авто-майнинга.\n\n"
             f"<b>Редкие находки.</b> Очень редко при майнинге выпадают FORM (со средних карт), Нефрит, Дракон, "
             f"Масса, Звезда и Туманность.\n\n"
             f"<b>Крафт.</b> «Прочее → Крафт»: из редких валют создаются уникальные карты с бонусами и дебаффами. "
             f"Шанс 60%, с осколками — 95%.\n\n"
             f"<b>Бонусы.</b> Ежедневный подарок и серия, задания дня, приглашение друзей.")


def owned_screen(uid, page, mode):
    u = get_user(uid)
    cards = q("SELECT card_id, level, tier FROM user_cards WHERE uid=? ORDER BY card_id", (uid,))
    title = "Мои карты" if mode == "c" else "Улучшения"
    if not cards:
        return (f"{e('miner')} <b>{title}</b>\n\nУ вас пока нет карт. Их можно купить в магазине (кнопка в меню).",
                [[BACK("menu")]])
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
        craft = " ⚗️" if c["craft"] else ""
        if mode == "c":
            mark = e("ok") + " " if active else ""
            tag = f" · ✨{tier}" if tier else ""
            lines.append(f"{mark}<b>{c['name']}</b>{craft} · Lv{lvl}/{MAX_LEVEL}{tag} · {syms_short(c)} · "
                         f"≈{fu(card_income(c, lvl, tier, p_bonus(u)))}/мин")
        elif lvl < MAX_LEVEL:
            co, xp, _ = upg_cost(c, lvl)
            lines.append(f"<b>{c['name']}</b>{craft} Lv{lvl}→{lvl + 1}: {e('coin')}{short(co)} · {e('xp')}{short(xp)}")
        elif tier < RARITY_MAX:
            lines.append(f"<b>{c['name']}</b>{craft} · Lv{lvl} · ✨ возвысить ({asc_cost(tier)} осколков)")
        else:
            lines.append(f"<b>{c['name']}</b>{craft} · {e('ok')} максимум")
        style = ("success" if active else None) if mode == "c" else None
        emo = ("ok" if active else cbtn_emo(c)) if mode == "c" else cbtn_emo(c)
        rows.append([B(f"{c['name']} · Lv{lvl}", f"card:{c['id']}:{mode}", emo, style)])
    if pages > 1:
        rows.append([B("‹", f"ol:{mode}:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"ol:{mode}:{(page + 1) % pages}")])
    rows.append([BACK("menu")])
    lines.append(f"\n{e('coin')} {num(u['coins'])} · {e('xp')} {num(u['xp'])} · {e('shard')} {num(u['shards'])}")
    return "\n".join(lines), rows


def card_screen(uid, cid, mode):
    u = get_user(uid)
    c = CARDS[cid]
    row = owned(uid, cid)
    bonus = p_bonus(u)
    craft = " ⚗️ <i>крафт</i>" if c["craft"] else ""
    header = f"{cem(c)} <b>{c['name']}</b>  <i>№{cid}</i>{craft}\n"
    fxt = fx_block(c["fx"])
    fx_part = f"\n<b>Особенности:</b>\n{fxt}" if fxt else ""
    if not row:
        s = [header,
             f"Майнит: <b>{syms_text(c)}</b>",
             f"Частота: <b>{cd_text(cid)}</b>",
             f"Шанс успеха: <b>{int(card_chance(c, 1) * 100)}%</b>"]
        if fx_part:
            s.append(fx_part)
        if c["craft"]:
            s.append(f"\n{e('craft')} Эту карту можно получить только в крафте.")
            return "\n".join(s), [[B("Крафт", "craft", "craft", "primary"), BACK("menu")]]
        if not c.get("shop", True):
            s.append("\n🎁 Эта карта не продаётся — её можно получить только в награду.")
            return "\n".join(s), [[BACK("ol:c:0")]]
        s += [f"\nЦена: {e('coin')} <b>{num(c['price'])}</b>", f"{e('coin')} Баланс: {num(u['coins'])}"]
        rows = [[B(f"Купить за {short(c['price'])}", f"buy:{cid}:{mode}", "coin",
                     "success" if u["coins"] >= c["price"] else None), BACK(f"cat:{c['shop_cat']}:0")]]
        return "\n".join(s), rows

    lvl, tier = row["level"], row["tier"] or 0
    lo, hi = unit_range(lvl)
    active = u["active_cid"] == cid
    mul = (1 + bonus) * c["fx"].get("yield", 1.0)
    cyc = "; ".join(f"{fu(lo * cpower(c, tier, sy) * mul)}–{fu(hi * cpower(c, tier, sy) * mul)} {sy}"
                    for sy in c["syms"])
    s = [header,
         f"Майнит: <b>{syms_text(c)}</b>",
         f"Частота: <b>{cd_text(cid, tier)}</b>",
         f"Редкость: <b>{rarity_name(tier)}</b>",
         f"Уровень: <b>{lvl}/{MAX_LEVEL}</b>",
         f"Шанс успеха: <b>{int(card_chance(c, lvl) * 100)}%</b>",
         f"За цикл: <b>{cyc}</b>",
         f"Доход ≈ {e('coin')} <b>{fu(card_income(c, lvl, tier, bonus))}</b>/мин",
         f"Статус: {e('ok') + ' активна' if active else 'не активна'}"]
    if fx_part:
        s.append(fx_part)
    se = get_season()
    if se:
        mp = card_points(se["cfg"], cid, False, tier)
        ap = card_points(se["cfg"], cid, True, tier)
        s.append(f"{bp_icon(se['cfg'])} Очки сезона: <b>{fpts(mp)}</b>/цикл · авто: "
                 + (f"<b>{fpts(ap)}</b>" if ap else "нет"))
    if tier >= ASC_MANUAL_TIER:
        s.append("🔓 Можно майнить вручную во время авто-майнинга")
    if tier >= ASC_XP_TIER:
        s.append("🔓 Авто-майнинг приносит XP")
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
        cost = asc_cost(tier)
        perk = ""
        if tier + 1 == ASC_MANUAL_TIER:
            perk = "\n🔓 Откроет ручной майнинг во время авто-майнинга (сохранится дальше)"
        elif tier + 1 == ASC_XP_TIER:
            perk = "\n🔓 Откроет получение XP при авто-майнинге"
        s.append(f"\n✨ <b>Возвышение {tier + 1}/{RARITY_MAX}</b>: {e('shard')} {cost} осколков → карта снова Lv1, "
                 f"все характеристики и скорость (КД) +{int(RARITY_STEP * 100)}% сверху{perk}")
        s.append(f"У вас осколков: {e('shard')} {num(u['shards'])}")
        rows.append([B(f"Возвысить за {cost}", f"asc:{cid}:{mode}", "shard",
                       "success" if u["shards"] >= cost else "primary")])
    else:
        s.append(f"\n{e('ok')} Максимальный уровень и редкость")
    back = {"s": f"cat:{c['shop_cat']}:0", "c": "ol:c:0", "u": "ol:u:0"}[mode]
    if not c.get("shop", True) and mode == "s":
        back = "ol:c:0"
    rows.append([BACK(back)])
    return "\n".join(s), rows


def shop_screen(uid):
    u = get_user(uid)
    have = {r["card_id"] for r in q("SELECT card_id FROM user_cards WHERE uid=?", (uid,))}
    text = (f"{e('miner')} <b>Магазин карт</b>\n\nВыберите категорию.\n\n"
            f"{e('coin')} Баланс: <b>{num(u['coins'])}</b>")
    rows = []
    for i, (n, a, b) in enumerate(CATS):
        ids_ = cat_ids(i)
        got = sum(1 for k in ids_ if k in have)
        btn = B(f"{n} · {got}/{len(ids_)}", f"cat:{i}:0", None, "primary")
        if i % 2 == 0:
            rows.append([btn])
        else:
            rows[-1].append(btn)
    rows.append([BACK("menu")])
    return text, rows


def cat_screen(uid, ci, page=0):
    u = get_user(uid)
    name, a, b = CATS[ci]
    have = {r["card_id"] for r in q("SELECT card_id FROM user_cards WHERE uid=?", (uid,))}
    ids = cat_ids(ci)
    pages = max(1, math.ceil(len(ids) / PAGE_CARDS))
    page = min(max(page, 0), pages - 1)
    chunk = ids[page * PAGE_CARDS:(page + 1) * PAGE_CARDS]
    lines = [f"{e('miner')} <b>{name}</b> · стр. {page + 1}/{pages}\n"]
    rows = []
    for k in chunk:
        c = CARDS[k]
        mark = e("ok") if k in have else ""
        lines.append(f"<b>{k}. {c['name']}</b> {mark}\n   {e('coin')} {short(c['price'])} · {syms_short(c)} · "
                     f"шанс {int(c['chance'] * 100)}% · {cd_text(k)}")
        rows.append([B(f"{c['name']} · {short(c['price'])}", f"card:{k}:s", "ok" if k in have else cbtn_emo(c),
                       "success" if (k not in have and u["coins"] >= c["price"]) else None)])
    if pages > 1:
        rows.append([B("‹", f"cat:{ci}:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"cat:{ci}:{(page + 1) % pages}")])
    rows.append([BACK("shop")])
    lines.append(f"\n{e('coin')} Баланс: <b>{num(u['coins'])}</b>")
    return "\n".join(lines), rows


# ════════════════════════════ ВАЛЮТЫ: СПИСКИ, ПОИСК ════════════════════════════
def last_page(uid, mode):
    try:
        return int(meta_get(f"cpg:{uid}:{mode}", "0"))
    except ValueError:
        return 0


def cur_screen(uid, mode, page=0):
    """Список валют по 5 штук. mode: buy — покупка, sell — продажа, inv — инвентарь. Страница запоминается."""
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
    meta_set(f"cpg:{uid}:{mode}", page)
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
        body += f"\n{e('hg')} курс через {left} сек."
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
        rows.append([B("Обновить курс", f"invr:{page}", "🔄", "primary"), BACK("menu")])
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
            [BACK(f"cl:buy:{last_page(uid, 'buy')}")]]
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
            [BACK(f"cl:sell:{last_page(uid, 'sell')}")]]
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
    qprog(uid, "buy", spend)
    return True, f"{e('ok')} Куплено <b>{fu(units)}</b> {sym} за {e('coin')} {num(spend)}"


def sell_units(uid, sym, amount):
    """Продаёт amount единиц sym; возвращает полученные монеты."""
    coins = sell_coins(amount, sym)
    add_bal(uid, sym, -amount)
    x("UPDATE users SET coins=coins+? WHERE uid=?", (coins, uid))
    if sym in RARE and coins > 0:
        add_xp(uid, max(1, coins // 20))
    qprog(uid, "sell", coins)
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


# ════════════════════════════ ПРОЧЕЕ: КРАФТ, ТОП, НАСТРОЙКИ ════════════════════════════
def other_screen(uid):
    se = get_season()
    sline = (f"{bp_icon(se['cfg'])} <b>Сезон</b> — «{esc(se['name'])}», осталось {fmt_dh(se['end'] - time.time())}\n"
             if se else f"🎫 <b>Сезон</b> — сейчас нет активного\n")
    text = (f"{e('other')} <b>Другое</b>\n\n{sline}"
            f"⚙️ <b>Настройки</b> — быстрый майнинг, уведомления")
    rows = [[B("Сезон и батл-пасс", "ssn", "🎫", "primary")],
            [B("Настройки", "stg", "⚙️")],
            [BACK("menu")]]
    return text, rows


def settings_screen(uid):
    u = get_user(uid)
    fast, notify = bool(u["fast"]), bool(u["notify"])
    text = (f"⚙️ <b>Настройки</b>\n\n"
            f"⚡ Быстрый майнинг: <b>{'включён' if fast else 'выключен'}</b>\n"
            f"<i>Включён: нижняя кнопка «{KB_MINE}» сразу майнит и присылает результат — без окон и лишних нажатий. "
            f"Выключен: открывается окно майнинга.</i>\n\n"
            f"🔔 Уведомления: <b>{'включены' if notify else 'выключены'}</b>\n"
            f"<i>Напоминание о подарке, конец авто-майнинга, находки при авто-майнинге.</i>")
    rows = [[B(f"Быстрый майнинг: {'ВКЛ' if fast else 'выкл'}", "stg:fast", "⚡", "success" if fast else None)],
            [B(f"Уведомления: {'ВКЛ' if notify else 'выкл'}", "stg:notify", "🔔", "success" if notify else None)],
            [BACK("oth")]]
    return text, rows


def top_screen(uid):
    top = q("SELECT uid, name, xp_total, coins FROM users ORDER BY xp_total DESC, coins DESC LIMIT 10")
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Топ игроков</b> (по опыту)\n"]
    for i, r in enumerate(top):
        mark = medals[i] if i < 3 else f"{i + 1}."
        me = " ← вы" if r["uid"] == uid else ""
        lines.append(f"{mark} {esc(r['name'])} · ур. {acc_level(r['xp_total'])} · {short(r['coins'])} {e('coin')}{me}")
    u = get_user(uid)
    place = q1("SELECT COUNT(*)+1 n FROM users WHERE xp_total>?", (u["xp_total"],))["n"]
    lines.append(f"\nВаше место: <b>{place}</b>")
    return "\n".join(lines), [[BACK("menu")]]


# ── крафт ──
def craft_pool(t):
    return [cid for cid, c in CARDS.items() if c["craft"] and c["grade"] == t]


def cost_text(cost):
    return " + ".join(f"{e(s)} {num(n)}" for s, n in cost.items())


def craft_menu_screen(uid):
    lines = [f"{e('craft')} <b>Крафт</b>\n",
             "Из дорогих редких валют можно создать <b>уникальные карты</b>, которых нет в магазине. "
             "У каждой свои бонусы и дебаффы.\n",
             f"Шанс успеха: <b>{int(CRAFT_BASE_CHANCE * 100)}%</b>, с осколками — <b>{int(CRAFT_BOOST_CHANCE * 100)}%</b>. "
             f"При неудаче сгорает {int((1 - CRAFT_REFUND) * 100)}% ресурсов.\n"]
    rows = []
    for t, cfg in CRAFT_TIERS.items():
        pool = craft_pool(t)
        got = sum(1 for cid in pool if owned(uid, cid))
        lines.append(f"<b>{cfg['name']}</b> · {cfg['grade']} · {got}/{len(pool)}\n   {cost_text(cfg['cost'])}")
        rows.append([B(f"{cfg['name']} · {got}/{len(pool)}", f"cr:{t}:0", "craft", "primary")])
    lines.append("\nНедостающие валюты можно купить в «Инвентарь → Купить».")
    rows.append([BACK("menu")])
    return "\n".join(lines), rows


def craft_tier_screen(uid, t, boost, notice=""):
    cfg = CRAFT_TIERS[t]
    u = get_user(uid)
    pool = craft_pool(t)
    free = [cid for cid in pool if not owned(uid, cid)]
    chance = CRAFT_BOOST_CHANCE if boost else CRAFT_BASE_CHANCE
    lines = [f"{e('craft')} <b>{cfg['name']}</b> · {cfg['grade']}\n",
             f"Случайная карта из тех, что ещё не собраны: <b>{len(free)}</b> из {len(pool)}\n",
             "<b>Ресурсы:</b>"]
    can = bool(free)
    for s, n in cfg["cost"].items():
        h = bal(uid, s)
        ok = h + 1e-9 >= n
        can = can and ok
        lines.append(f"{e('ok') if ok else e('no')} {e(s)} {s}: {fu(h)} / {num(n)}")
    if boost:
        ok = u["shards"] >= cfg["shards"]
        can = can and ok
        lines.append(f"{e('ok') if ok else e('no')} {e('shard')} Осколки: {num(u['shards'])} / {cfg['shards']}")
    lines.append(f"\nШанс успеха: <b>{int(chance * 100)}%</b>")
    if not boost:
        lines.append(f"<i>Усилить до {int(CRAFT_BOOST_CHANCE * 100)}% можно за {cfg['shards']} осколков.</i>")
    lines.append(f"При неудаче возвращается {int(CRAFT_REFUND * 100)}% ресурсов (осколки не возвращаются).")
    text = "\n".join(lines)
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("Скрафтить", f"crd:{t}:{int(boost)}", "craft", "success" if can else "primary")],
            [B(f"Осколки ({cfg['shards']}): {'ВКЛ' if boost else 'выкл'}", f"cr:{t}:{int(not boost)}", "shard",
               "success" if boost else None)],
            [B("Какие карты можно получить", f"crp:{t}", "miner")],
            [BACK("craft")]]
    return text, rows


def craft_pool_screen(uid, t):
    cfg = CRAFT_TIERS[t]
    lines = [f"{e('craft')} <b>{cfg['name']}</b> · карты\n"]
    for cid in craft_pool(t):
        c = CARDS[cid]
        mark = f" {e('ok')}" if owned(uid, cid) else ""
        lines.append(f"<b>{c['name']}</b>{mark} · {e(c['sym'])} {c['sym']} · шанс {int(c['chance'] * 100)}% · "
                     f"{cd_text(cid)}\n{fx_block(c['fx'])}")
    return "\n\n".join(lines), [[BACK(f"cr:{t}:0")]]


def do_craft(uid, t, boost):
    """Возвращает (статус 'err'|'ok'|'fail', текст, id полученной карты)."""
    cfg = CRAFT_TIERS.get(t)
    if not cfg:
        return "err", "Неизвестный рецепт", None
    free = [cid for cid in craft_pool(t) if not owned(uid, cid)]
    if not free:
        return "err", "Все карты этого рецепта уже у вас", None
    for s, n in cfg["cost"].items():
        if bal(uid, s) + 1e-9 < n:
            return "err", f"Не хватает {s}: нужно {num(n)}, у вас {fu(bal(uid, s))}", None
    u = get_user(uid)
    if boost and u["shards"] < cfg["shards"]:
        return "err", f"Не хватает осколков: нужно {cfg['shards']}, у вас {u['shards']}", None
    for s, n in cfg["cost"].items():
        add_bal(uid, s, -n)
    if boost:
        x("UPDATE users SET shards=shards-? WHERE uid=?", (cfg["shards"], uid))
    chance = CRAFT_BOOST_CHANCE if boost else CRAFT_BASE_CHANCE
    if random.random() < chance:
        cid = random.choice(free)
        x("INSERT INTO user_cards(uid,card_id,level,ready_at,tier) VALUES(?,?,1,0,0)", (uid, cid))
        if not u["active_cid"]:
            x("UPDATE users SET active_cid=? WHERE uid=?", (cid, uid))
        c = CARDS[cid]
        txt = (f"🎉 <b>Крафт удался!</b>\nВы получили карту <b>{c['name']}</b> · {e(c['sym'])} {c['sym']}\n"
               f"{fx_block(c['fx'])}")
        return "ok", txt, cid
    back = []
    for s, n in cfg["cost"].items():
        r = int(n * CRAFT_REFUND)
        if r > 0:
            add_bal(uid, s, r)
            back.append(f"{e(s)} {num(r)}")
    txt = f"{e('fail')} <b>Крафт не удался.</b> Ресурсы сгорели."
    if back:
        txt += "\nВозвращено: " + " · ".join(back)
    return "fail", txt, None


# ════════════════════════════ БОНУСЫ, ЗАДАНИЯ, ДРУЗЬЯ ════════════════════════════
def bonus_screen(uid, notice=""):
    u = get_user(uid)
    td = today()
    ready = u["bonus_day"] != td
    streak = u["bonus_streak"] if u["bonus_day"] in (td, td - 1) else 0
    if ready:
        status = f"{e('ok')} Подарок готов — заберите!"
        nxt = streak + 1 if u["bonus_day"] == td - 1 else 1
    else:
        status = f"{e('hg')} Следующий подарок через <b>{fmt_hm(left_today())}</b>"
        nxt = streak + 1
    to_bonus = (-nxt) % STREAK_DAYS   # сколько дней после следующего сбора до бонуса серии
    qs = quests_of(td)
    rows_q = {r["qid"]: r for r in q("SELECT * FROM quests WHERE uid=? AND day=?", (uid, td))}
    done = sum(1 for qid in qs if rows_q.get(qid) and rows_q[qid]["claimed"])
    text = (f"{e('bonus')} <b>Бонусы</b>\n\n"
            f"<b>Ежедневный подарок:</b> {e('coin')} {DAILY_BONUS}\n{status}\n"
            f"Серия: <b>{streak}</b> дн. · каждые {STREAK_DAYS} дней подряд +{e('coin')} {STREAK_BONUS}"
            f"{' (следующий сбор — с бонусом!)' if to_bonus == 0 else ' (до бонуса: ' + str(to_bonus) + ' дн.)'}\n\n"
            f"<b>Задания дня:</b> выполнено {done}/3\n"
            f"<b>Друзья:</b> приглашено {u['refs']} · за каждого {e('coin')} {REF_BONUS}")
    if notice:
        text = notice + "\n\n" + text
    first = (B(f"Забрать подарок · {DAILY_BONUS}", "bn:claim", "bonus", "success") if ready
             else B("Подарок получен", "noop", "ok"))
    rows = [[first], [B(f"Задания дня {done}/3", "qs", "up", "primary")],
            [B("Пригласить друзей", "ref", "xp")], [BACK("menu")]]
    return text, rows


def quests_screen(uid, notice=""):
    td = today()
    qs = quests_of(td)
    got = {r["qid"]: r for r in q("SELECT * FROM quests WHERE uid=? AND day=?", (uid, td))}
    lines = [f"{e('up')} <b>Задания дня</b>\n"]
    rows = []
    claimed = 0
    for qid in qs:
        name, goal, reward = QUEST_DEFS[qid]
        r = got.get(qid)
        prog = r["progress"] if r else 0
        if r and r["claimed"]:
            claimed += 1
            lines.append(f"{e('ok')} {name}: {short(goal)} — награда получена")
        elif prog >= goal:
            lines.append(f"{e('ok')} {name}: <b>{short(prog)}/{short(goal)}</b> — готово!")
            rows.append([B(f"Забрать · {reward}", f"qc:{qid}", "coin", "success")])
        else:
            lines.append(f"▫️ {name}: <b>{short(prog)}/{short(goal)}</b> · {e('coin')} {reward}")
    lines.append(f"\nЗа все три задания дополнительно: {e('coin')} {ALL_QUESTS_BONUS}")
    lines.append(f"{e('hg')} Новые задания через {fmt_hm(left_today())}")
    text = "\n".join(lines)
    if notice:
        text = notice + "\n\n" + text
    rows.append([B("Обновить", "qs", "🔄", "primary"), BACK("bonus")])
    return text, rows


def ref_screen(uid):
    u = get_user(uid)
    link = f"https://t.me/{BOT_USERNAME}?start=ref{uid}"
    text = (f"{e('xp')} <b>Друзья</b>\n\n"
            f"Отправьте другу свою ссылку. Когда он пройдёт проверку в боте:\n"
            f"• вы получите {e('coin')} <b>{REF_BONUS}</b> монет\n"
            f"• друг получит {e('coin')} <b>{REF_WELCOME}</b> монет\n\n"
            f"Ваша ссылка:\n<code>{link}</code>\n\n"
            f"Приглашено друзей: <b>{u['refs']}</b>")
    return text, [[BACK("bonus")]]


def register_ref(uid, rid):
    """Запоминает, кто пригласил нового игрока (награда — после прохождения капчи)."""
    if rid != uid and not get_user(uid) and meta_get(f"ref:{uid}") is None:
        meta_set(f"ref:{uid}", rid)


async def apply_ref(uid):
    r = meta_get(f"ref:{uid}")
    if not r or r == "done":
        return
    meta_set(f"ref:{uid}", "done")
    rid = int(r)
    if rid == uid or not get_user(rid):
        return
    x("UPDATE users SET coins=coins+? WHERE uid=?", (REF_WELCOME, uid))
    x("UPDATE users SET coins=coins+?, refs=refs+1 WHERE uid=?", (REF_BONUS, rid))
    try:
        await BOT.send_message(uid, f"{e('bonus')} Бонус за приглашение: {e('coin')} <b>{REF_WELCOME}</b> монет!")
    except Exception:
        pass
    try:
        await BOT.send_message(rid, f"{e('bonus')} Ваш друг зашёл в бота! Награда: {e('coin')} <b>{REF_BONUS}</b> монет.")
    except Exception:
        pass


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
PAUSE_TEXT = ("⏸ <b>Бот на паузе</b>\n\nИдут технические работы. Таймеры майнинга и авто-майнинг заморожены "
              "и продолжатся после запуска — ничего не потеряется.")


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
    a_in = State()


class Gate(BaseMiddleware):
    """Пауза и капча. Пауза — все, кроме админов, ждут. Капча — пока не пройдена, ничего нельзя. Бан — навсегда."""

    async def __call__(self, handler, event, data):
        u = data.get("event_from_user")
        if u is None or u.is_bot or u.id in ADMINS:
            return await handler(event, data)
        if PAUSED:
            if isinstance(event, Message) and event.successful_payment:
                return await handler(event, data)     # уже оплаченное обязательно зачисляем
            if isinstance(event, PreCheckoutQuery):
                await event.answer(ok=False, error_message="Бот на паузе, попробуйте позже")
            elif isinstance(event, CallbackQuery):
                await alert(event, "⏸ Бот на паузе. Таймеры заморожены, ничего не потеряется.")
            elif isinstance(event, Message):
                await BOT.send_message(event.chat.id, PAUSE_TEXT)
            return None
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
            text = event.text or ""
            is_start = text.startswith("/start")
            if is_start:
                parts = text.split(maxsplit=1)
                if len(parts) > 1 and parts[1].startswith("ref") and parts[1][3:].isdigit():
                    register_ref(u.id, int(parts[1][3:]))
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
        await apply_ref(uid)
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
    uid = m.from_user.id
    if get_user(uid)["fast"]:
        await fast_mine(uid, m.chat.id)          # быстрый режим: сразу результат
    else:
        await send_mining(uid, m.chat.id)        # обычный режим: окно майнинга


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
    if manual_blocked(u):
        return await alert(ev, "Идёт авто-майнинг — вручную майнить нельзя")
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
    if manual_blocked(get_user(uid)):
        return await alert(ev, "Идёт авто-майнинг — вручную майнить нельзя")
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
    if minutes not in AUTO_PRICE:
        return await ev.answer()
    u = get_user(uid)
    cid = u["active_cid"]
    if not cid or not owned(uid, cid):
        return await alert(ev, "Нет активной карты")
    if auto_active(u) and u["auto_cid"] != cid:
        return await alert(ev, "Авто-майнинг уже работает на другой карте — он возможен только на одной карте")
    cost = auto_cost(cid, minutes)
    if u["coins"] < cost:
        t, r = auto_screen(uid, f"{e('no')} Не хватает монет: нужно {num(cost)}, у вас {num(u['coins'])}")
        return await show(ev, t, r)
    now = time.time()
    if auto_on(u):    # продление уже идущего
        x("UPDATE users SET coins=coins-?, auto_until=? WHERE uid=?", (cost, u["auto_until"] + minutes * 60, uid))
    else:             # новый запуск
        x("UPDATE users SET coins=coins-?, auto_cid=?, auto_until=?, auto_next=0 WHERE uid=?",
          (cost, cid, now + minutes * 60, uid))
    schedule_menu_update(uid)
    word = "1 ч" if minutes == 60 else f"{minutes} мин"
    t, r = auto_screen(uid, f"{e('ok')} Авто-майнинг включён на <b>{word}</b> · списано {e('coin')} {cost}")
    await show(ev, t, r)


@router.callback_query(F.data == "aoff")
async def h_aoff(ev: CallbackQuery):
    if not auto_active(get_user(ev.from_user.id)):
        t, r = auto_screen(ev.from_user.id)
        return await show(ev, t, r)
    t, r = auto_off_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "aoffy")
async def h_aoffy(ev: CallbackQuery):
    uid = ev.from_user.id
    x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
    schedule_menu_update(uid)
    t, r = auto_screen(uid, f"{e('ok')} Авто-майнинг остановлен. Возобновить его нельзя — запустите новый.")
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
            f"<b>Осколки</b> нужны для возвышения карт (до {RARITY_MAX} раз) и для усиления шанса крафта до "
            f"{int(CRAFT_BOOST_CHANCE * 100)}%. Из майнинга осколки не выпадают.\n\n"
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
    elif p.startswith("pass:"):
        se = get_season()
        r_ = sp_row(se["sid"], q_.from_user.id) if se else None
        ok = bool(se) and str(se["sid"]) == p.split(":")[1] and not (r_ and r_["premium"])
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
    elif payload.startswith("pass:"):
        se = get_season()
        if se:
            set_premium(uid, se["sid"])
        text = f"{e('ok')} Премиум-пасс активирован! Заберите награды в «Другое → Сезон»."
        rows = [[B("Открыть пасс", "ssn", "🎫", "success")]]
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
    if int(cid) not in CARDS:
        return await ev.answer()
    t, r = card_screen(ev.from_user.id, int(cid), mode)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("buy:"))
async def h_buy_card(ev: CallbackQuery):
    _, cid, mode = ev.data.split(":")
    cid = int(cid)
    uid = ev.from_user.id
    c = CARDS[cid]
    u = get_user(uid)
    if not c.get("shop", True):
        return await alert(ev, "Эту карту нельзя купить — только в крафте или как награду")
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
    # авто-майнинг работает только на одной карте: пока он идёт, менять карту нельзя
    if auto_active(u) and u["auto_cid"] != cid:
        return await alert(ev, "Идёт авто-майнинг на другой карте. Сменить карту можно после его окончания "
                               "или остановки (остановленный авто-майнинг возобновить нельзя).")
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
    qprog(uid, "upg", 1)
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
    cost = asc_cost(tier)
    u = get_user(uid)
    if u["shards"] < cost:
        return await alert(ev, f"Не хватает осколков: нужно {cost}, у вас {u['shards']}")
    x("UPDATE users SET shards=shards-? WHERE uid=?", (cost, uid))
    x("UPDATE user_cards SET tier=tier+1, level=1 WHERE uid=? AND card_id=?", (uid, cid))
    t, r = card_screen(uid, cid, mode)
    extra = ""
    if tier + 1 == ASC_MANUAL_TIER:
        extra = "\n🔓 Теперь можно майнить вручную даже при авто-майнинге!"
    elif tier + 1 == ASC_XP_TIER:
        extra = "\n🔓 Теперь авто-майнинг приносит XP!"
    await show(ev, f"{e('ok')} <b>Возвышение {tier + 1}/{RARITY_MAX}!</b>{extra}\n\n" + t, r, toast="✨ Возвышено")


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


@router.callback_query(F.data.startswith("invr"))
async def h_invr(ev: CallbackQuery):
    """Обновление курса остаётся на той же странице списка."""
    parts = ev.data.split(":")
    page = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else last_page(ev.from_user.id, "inv")
    t, r = cur_screen(ev.from_user.id, "inv", page)
    await show(ev, t, r, toast="Курс обновлён 🔄")


@router.callback_query(F.data.startswith("srch:"))
async def h_srch(ev: CallbackQuery, state: FSMContext):
    mode = ev.data.split(":")[1]
    await show(ev, "🔍 <b>Поиск валюты</b>\n\nОтправьте название или его часть, например <code>нек</code>.",
               [[BACK(f"cl:{mode}:{last_page(ev.from_user.id, mode)}")]])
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
    await show(ev, f"{e('promo')} <b>Промокод</b>\n\nОтправьте промокод сообщением.", [[BACK("menu")]])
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
    await edit_prompt(data, f"{e('promo')} <b>Промокод</b>\n\n" + text,
                      [[B("Ещё промокод", "promo", "promo"), BACK("menu")]])


# ---------- бонусы, задания, друзья ----------
@router.callback_query(F.data == "bonus")
async def h_bonus(ev: CallbackQuery):
    t, r = bonus_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "bn:claim")
async def h_bn_claim(ev: CallbackQuery):
    uid = ev.from_user.id
    u = get_user(uid)
    td = today()
    if u["bonus_day"] == td:
        return await alert(ev, "Сегодня подарок уже получен")
    streak = u["bonus_streak"] + 1 if u["bonus_day"] == td - 1 else 1
    reward = DAILY_BONUS
    extra = ""
    if streak % STREAK_DAYS == 0:
        reward += STREAK_BONUS
        extra = f"\n🔥 Серия {streak} дн. — бонус {e('coin')} +{STREAK_BONUS}!"
    x("UPDATE users SET coins=coins+?, bonus_day=?, bonus_streak=? WHERE uid=?", (reward, td, streak, uid))
    t, r = bonus_screen(uid, f"{e('ok')} Подарок получен: {e('coin')} <b>+{reward}</b>{extra}")
    await show(ev, t, r, toast="🎁 Подарок получен")


@router.callback_query(F.data == "qs")
async def h_qs(ev: CallbackQuery):
    t, r = quests_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("qc:"))
async def h_qc(ev: CallbackQuery):
    uid = ev.from_user.id
    qid = ev.data.split(":")[1]
    td = today()
    if qid not in QUEST_DEFS or qid not in quests_of(td):
        return await ev.answer()
    r = q1("SELECT * FROM quests WHERE uid=? AND day=? AND qid=?", (uid, td, qid))
    name, goal, reward = QUEST_DEFS[qid]
    if not r or r["progress"] < goal:
        return await alert(ev, "Задание ещё не выполнено")
    if r["claimed"]:
        return await alert(ev, "Награда уже получена")
    x("UPDATE quests SET claimed=1 WHERE uid=? AND day=? AND qid=?", (uid, td, qid))
    x("UPDATE users SET coins=coins+? WHERE uid=?", (reward, uid))
    notice = f"{e('ok')} Награда за задание: {e('coin')} <b>+{reward}</b>"
    n = q1("SELECT COUNT(*) n FROM quests WHERE uid=? AND day=? AND claimed=1", (uid, td))["n"]
    if n >= 3:
        x("UPDATE users SET coins=coins+? WHERE uid=?", (ALL_QUESTS_BONUS, uid))
        notice += f"\n🏅 Все задания дня выполнены! Бонус: {e('coin')} <b>+{ALL_QUESTS_BONUS}</b>"
    t, rows = quests_screen(uid, notice)
    await show(ev, t, rows)


@router.callback_query(F.data == "ref")
async def h_ref(ev: CallbackQuery):
    t, r = ref_screen(ev.from_user.id)
    await show(ev, t, r)


# ---------- прочее: крафт, топ, настройки ----------
@router.callback_query(F.data == "oth")
async def h_oth(ev: CallbackQuery):
    t, r = other_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "top")
async def h_top(ev: CallbackQuery):
    t, r = top_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data == "stg")
async def h_stg(ev: CallbackQuery):
    t, r = settings_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("stg:"))
async def h_stg_toggle(ev: CallbackQuery):
    uid = ev.from_user.id
    key = ev.data.split(":")[1]
    col = {"fast": "fast", "notify": "notify"}.get(key)
    if not col:
        return await ev.answer()
    x(f"UPDATE users SET {col}=1-{col} WHERE uid=?", (uid,))
    t, r = settings_screen(uid)
    await show(ev, t, r, toast="Сохранено ✅")


@router.callback_query(F.data == "craft")
async def h_craft(ev: CallbackQuery):
    t, r = craft_menu_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("cr:"))
async def h_cr(ev: CallbackQuery):
    _, t, b = ev.data.split(":")
    if int(t) not in CRAFT_TIERS:
        return await ev.answer()
    tt, r = craft_tier_screen(ev.from_user.id, int(t), bool(int(b)))
    await show(ev, tt, r)


@router.callback_query(F.data.startswith("crp:"))
async def h_crp(ev: CallbackQuery):
    t = int(ev.data.split(":")[1])
    if t not in CRAFT_TIERS:
        return await ev.answer()
    tt, r = craft_pool_screen(ev.from_user.id, t)
    await show(ev, tt, r)


@router.callback_query(F.data.startswith("crd:"))
async def h_crd(ev: CallbackQuery):
    uid = ev.from_user.id
    _, t, b = ev.data.split(":")
    t, boost = int(t), bool(int(b))
    status, text, cid = do_craft(uid, t, boost)
    if status == "err":
        return await alert(ev, text)
    tt, rows = craft_tier_screen(uid, t, boost, text)
    if cid:
        rows.insert(0, [B("Открыть карту", f"card:{cid}:c", "miner", "success")])
    await show(ev, tt, rows, toast="🎉 Успех!" if status == "ok" else "Не повезло")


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
    state = "⏸ <b>на паузе</b> (/unpause)" if PAUSED else "▶️ работает (/pause — поставить на паузу)"
    text = (f"🛠 <b>Админ-панель</b>\n\nСтатус бота: {state}\n\n"
            f"👥 Игроков: <b>{r['n']}</b> · онлайн за 24ч: <b>{r2['d1'] or 0}</b>\n"
            f"{e('coin')} Монет в игре: <b>{short(r['coins'])}</b>\n⭐ Получено звёзд: <b>{r['stars']}</b>\n\nВыберите раздел:")
    rows = [[B("Статистика", "a:stats", "📊"), B("Игроки", "a:users", "👥")],
            [B("Курсы", "a:rates", "up", "primary"), B("Выдать", "a:give", "coin", "success")],
            [B("Сбросы", "a:reset", "🔄", "danger"), B("Промокоды", "a:promo", "promo")],
            [B("Рассылка", "a:bc", "📢"), B("Рассылки", "a:bcl", "🗂")],
            [B("Карты", "a:cards:0", "miner", "primary"), B("Сезоны", "a:sz", "🎫", "primary")],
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


@ar.message(Command("pause"))
async def a_cmd_pause(m: Message, state: FSMContext):
    await state.clear()
    if PAUSED:
        return await m.answer("⏸ Бот уже на паузе. Снять паузу: /unpause")
    do_pause()
    await m.answer("⏸ <b>Бот поставлен на паузу.</b>\n\nИгроки не могут ничего делать, курсы, КД и авто-майнинг заморожены. "
                   "Администраторы работают как обычно. Все данные хранятся в базе.\n\nСнять паузу: /unpause")


@ar.message(Command("unpause"))
async def a_cmd_unpause(m: Message, state: FSMContext):
    await state.clear()
    if not PAUSED:
        return await m.answer("▶️ Бот и так работает. Поставить на паузу: /pause")
    delta = do_unpause()
    for r in q("SELECT uid FROM users WHERE menu_open=1 AND menu_msg>0 AND active_cid>0"):
        schedule_menu_update(r["uid"])
    await m.answer(f"▶️ <b>Пауза снята.</b>\n\nПауза длилась {fmt_hm(delta)}. Все КД и время авто-майнинга сдвинуты на это "
                   f"время — игроки ничего не потеряли.")


@ar.callback_query(F.data == "a:home")
async def a_home(ev: CallbackQuery):
    t, r = panel_screen()
    await show(ev, t, r)


@ar.callback_query(F.data == "a:stats")
async def a_stats(ev: CallbackQuery):
    r, r2, cards, promos = stats()
    top = q("SELECT card_id, COUNT(*) n FROM user_cards GROUP BY card_id ORDER BY n DESC LIMIT 5")
    tops = "\n".join(f"  {CARDS[t['card_id']]['name']} — {t['n']}" for t in top if t["card_id"] in CARDS) or "  —"
    crafted = q1("SELECT COUNT(*) n FROM user_cards WHERE card_id>100")["n"]
    autos = q1("SELECT COUNT(*) n FROM users WHERE auto_cid>0 AND auto_until>?", (time.time(),))["n"]
    text = (f"📊 <b>Статистика</b>\n\n👥 Всего игроков: <b>{r['n']}</b>\n"
            f"🟢 Онлайн 24ч: {r2['d1'] or 0} · 7д: {r2['d7'] or 0}\n🆕 Новых за 24ч: {r2['new'] or 0}\n\n"
            f"{e('coin')} Монет суммарно: {num(r['coins'])}\n{e('shard')} Осколков: {num(r['shards'])}\n"
            f"{e('miner')} Карт куплено: {cards} (из крафта: {crafted})\n{e('pick')} Циклов майнинга: {num(r['mined'])}\n"
            f"🤖 Авто-майнинг сейчас: {autos}\n"
            f"⭐ Звёзд получено: {r['stars']}\n🎟 Промокодов: {promos}\n\n<b>Популярные карты:</b>\n{tops}")
    await show(ev, text, [[BACK("a:home")]])


def user_card_text(uid):
    u = get_user(uid)
    if not u:
        return None
    cnt = q1("SELECT COUNT(*) n FROM user_cards WHERE uid=?", (uid,))["n"]
    bals = "\n".join(f"  {e(r['sym'])} {r['sym']}: {fu(r['amount'])}" for r in
                     q("SELECT * FROM balances WHERE uid=? AND amount>0", (uid,))) or "  —"
    auto = (f"авто {fmt_left(u['auto_until'] - time.time())}" if auto_active(u) else "авто выкл")
    return (f"👤 <b>{esc(u['name'])}</b> @{esc(u['username'] or '—')}\nID: <code>{uid}</code>\n"
            f"Уровень: {acc_level(u['xp_total'])} · XP: {num(u['xp'])} (всего {num(u['xp_total'])})\n"
            f"{e('coin')} {num(u['coins'])} · {e('shard')} {num(u['shards'])} · карт: {cnt} · {auto}\n"
            f"Циклов: {num(u['mined'])} · ⭐ {u['stars']} · серия: {u['bonus_streak']} · друзей: {u['refs']}\n"
            f"В игре с {ts_str(u['joined'])}, был {ts_str(u['last_seen'])}\n\n"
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
        hint = ("Отправьте: <code>ID номер_карты</code> (1–30 — магазин, 101–120 — крафт, 1001+ — созданные вами). "
                "Пример: <code>123456 5</code>")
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
    x("DELETE FROM quests WHERE uid=?", (uid,))
    x("UPDATE users SET coins=?, shards=0, xp=0, xp_total=0, mined=0, active_cid=0, next_mine=0, "
      "auto_cid=0, auto_until=0, auto_next=0, bonus_day=0, bonus_streak=0 WHERE uid=?", (START_COINS, uid))


@ar.callback_query(F.data == "a:reset")
async def a_reset(ev: CallbackQuery):
    text = "🔄 <b>Сбросы</b>\n\nВыберите действие:"
    rows = [[B("Сбросить игрока (по ID)", "a:ru", "👤", "danger")],
            [B("Сбросить КД всем", "a:rcd", "hg"), B("Курсы к базовым", "a:rall", "up")],
            [B("Сбросить ВСЕХ игроков", "a:wipe", "⚠️", "danger")],
            [BACK("a:home")]]
    await show(ev, text, rows)


@ar.callback_query(F.data == "a:rcd")
async def a_rcd(ev: CallbackQuery):
    x("UPDATE users SET next_mine=0, auto_next=0")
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
        load_custom_cards()
        season_invalidate()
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


# ════════════════════════════ КАРТЫ: СОЗДАНИЕ, ЭМОДЗИ, УДАЛЕНИЕ ════════════════════════════
BASE_CARDS = dict(CARDS)      # встроенные карты (до загрузки созданных админом)
CUSTOM_FIRST_ID = 1001
DRAFT = {}                    # черновики создаваемых карт по id админа
SHOP_CAT_NAMES = [n for n, _, _ in CATS]
FX_KEYS = {"yield": (0.1, 5), "chance": (-0.5, 0.5), "xp": (0.1, 5), "crit": (0, 1),
           "gold": (0, 2), "drop": (0, 10), "fail": (0, 1)}


def cem(c):
    """Эмодзи карты: уникальное (если задано) или стандартное."""
    if c.get("emoji"):
        return f'<tg-emoji emoji-id="{c["emoji"]}">⛏</tg-emoji>'
    return e("miner")


def cbtn_emo(c):
    """Иконка кнопки карты: уникальная или эмодзи добываемой валюты."""
    return (c["emoji"], "⛏") if c.get("emoji") else c["sym"]


def syms_text(c):
    return " + ".join(f"{e(s)} {s}" for s in c["syms"])


def syms_short(c):
    return "".join(e(s) for s in c["syms"]) + " " + "/".join(c["syms"])


def cat_ids(ci):
    """Карты категории магазина: встроенные + созданные админом."""
    _, a, b = CATS[ci]
    ids = [k for k in range(a, b + 1) if k in CARDS]
    ids += sorted(k for k, c in CARDS.items() if c.get("custom") and c.get("shop_cat") == ci)
    return ids


def make_custom(cid, d):
    syms = [s for s in d.get("syms", []) if s in CUR_BASE] or ["DOGS"]
    price = max(1, int(d["price"]))
    ch = min(0.95, max(0.05, float(d["chance"]) / 100))
    cd = max(1.0, float(d["cd"]))
    payback = max(10.0, float(d.get("payback", 1000)))
    ev = ch + (1 - ch) * FAIL_SHARE
    pw = {s: round(price / (payback * ev * 1.5 * CUR_BASE[s] * len(syms)) * (cd / 60), 8) for s in syms}
    sc = d.get("shop_cat")
    return dict(id=cid, name=str(d["name"])[:24], price=price, sym=syms[0], syms=syms, pw=pw, chance=ch,
                ub=max(100, int(price * 0.11)), g=10 ** (1 / 8), power=pw[syms[0]], legend=False,
                cat=sc if sc is not None else 1, cd=cd, craft=False, grade=0, fx=dict(d.get("fx") or {}),
                shop=sc is not None, shop_cat=sc, emoji=str(d.get("emoji") or "") or None, custom=True,
                payback=payback)


def load_custom_cards():
    """Собирает CARDS заново: встроенные − удалённые + созданные админом. Лишние карты у игроков убираются."""
    CARDS.clear()
    CARDS.update(BASE_CARDS)
    try:
        gone = json.loads(meta_get("del_base", "[]") or "[]")
    except ValueError:
        gone = []
    for cid in gone:
        CARDS.pop(int(cid), None)
    for r in q("SELECT id, data FROM custom_cards ORDER BY id"):
        try:
            CARDS[r["id"]] = make_custom(r["id"], json.loads(r["data"]))
        except Exception:
            log.exception("custom card %s", r["id"])
    ids = list(CARDS)
    x(f"DELETE FROM user_cards WHERE card_id NOT IN ({','.join('?' * len(ids))})", ids)


def next_card_id():
    r = q1("SELECT MAX(id) m FROM custom_cards")
    return max(CUSTOM_FIRST_ID - 1, (r["m"] or 0)) + 1


def new_draft():
    return dict(name="", price=10000, syms=[], chance=65, cd=30, payback=1000, shop_cat=0, fx={}, emoji="")


def delete_card(cid):
    """Удаляет карту у всех. Владельцам возвращаются деньги (крафтовые — ресурсы крафта).
    Возвращает (список владельцев, текст возврата)."""
    c = CARDS.get(cid)
    if not c:
        return [], ""
    owners = [r["uid"] for r in q("SELECT uid FROM user_cards WHERE card_id=?", (cid,))]
    x("DELETE FROM user_cards WHERE card_id=?", (cid,))
    for uid in owners:
        if c["craft"]:
            for s_, n_ in CRAFT_TIERS[c["grade"]]["cost"].items():
                add_bal(uid, s_, n_)
        else:
            x("UPDATE users SET coins=coins+? WHERE uid=?", (c["price"], uid))
        u = get_user(uid)
        if u["active_cid"] == cid:
            nxt = q1("SELECT card_id FROM user_cards WHERE uid=? ORDER BY card_id LIMIT 1", (uid,))
            x("UPDATE users SET active_cid=? WHERE uid=?", (nxt["card_id"] if nxt else 0, uid))
        if u["auto_cid"] == cid:
            x("UPDATE users SET auto_cid=0, auto_until=0 WHERE uid=?", (uid,))
        schedule_menu_update(uid)
    if c.get("custom"):
        x("DELETE FROM custom_cards WHERE id=?", (cid,))
    else:
        try:
            gone = json.loads(meta_get("del_base", "[]") or "[]")
        except ValueError:
            gone = []
        if cid not in gone:
            gone.append(cid)
        meta_set("del_base", json.dumps(gone))
    CARDS.pop(cid, None)
    purge_card_from_season(cid)
    if c["craft"]:
        refund = " + ".join(f"{e(s_)} {num(n_)}" for s_, n_ in CRAFT_TIERS[c["grade"]]["cost"].items())
    else:
        refund = f"{e('coin')} {num(c['price'])}"
    return owners, refund


# ════════════════════════════ СЕЗОН И БАТЛ-ПАСС: ЯДРО ════════════════════════════
SEASON_CACHE = {"t": 0.0, "v": None}


def default_cfg():
    return dict(emoji="", bpname="Очки сезона", pph=60, auto_on=False, auto_pct=50, pc={}, levels=[],
                paid=False, price=100, cur="stars", grant_on_end=True)


def season_invalidate():
    SEASON_CACHE["t"] = 0.0


def season_from_row(r):
    cfg = default_cfg()
    try:
        cfg.update(json.loads(r["cfg"] or "{}"))
    except ValueError:
        pass
    return dict(sid=r["sid"], name=r["name"], start=r["t_start"], end=r["t_end"], cfg=cfg)


def get_season():
    now = time.time()
    if now - SEASON_CACHE["t"] < 5:
        return SEASON_CACHE["v"]
    r = q1("SELECT * FROM seasons WHERE status='active' ORDER BY sid DESC LIMIT 1")
    SEASON_CACHE["v"] = season_from_row(r) if r else None
    SEASON_CACHE["t"] = now
    return SEASON_CACHE["v"]


def save_season(se):
    x("UPDATE seasons SET name=?, t_end=?, cfg=? WHERE sid=?",
      (se["name"], se["end"], json.dumps(se["cfg"], ensure_ascii=False), se["sid"]))
    season_invalidate()


def create_season(name, days):
    now = time.time()
    sid = x("INSERT INTO seasons(name,t_start,t_end,status,cfg) VALUES(?,?,?,?,?)",
            (name, now, now + days * 86400, "active", json.dumps(default_cfg(), ensure_ascii=False))).lastrowid
    season_invalidate()
    return sid


def bp_icon(cfg):
    if cfg.get("emoji"):
        return f'<tg-emoji emoji-id="{cfg["emoji"]}">🎫</tg-emoji>'
    return "🎫"


def bp_emo(cfg):
    return (cfg["emoji"], "🎫") if cfg.get("emoji") else "🎫"


def fmt_dh(sec):
    d, rem = divmod(int(max(0, sec)), 86400)
    h = rem // 3600
    return f"{d} д {h} ч" if d else f"{h} ч {rem % 3600 // 60:02d} мин"


def fpts(v):
    return f"{float(v):.2f}".rstrip("0").rstrip(".") or "0"


def season_line():
    se = get_season()
    if not se:
        return ""
    return f"\n{bp_icon(se['cfg'])} Сезон «{esc(se['name'])}» · осталось {fmt_dh(se['end'] - time.time())}"


def _rr(v):
    """Вероятностное округление: 0.3 очка = 30% шанс получить 1."""
    f = math.floor(v)
    return int(f + (1 if random.random() < v - f else 0))


def card_points(cfg, cid, auto, tier=0):
    """Ожидаемое число очков сезона за один цикл карты (ручной или авто-майнинг)."""
    c = CARDS.get(cid)
    if not c:
        return 0.0
    ov = cfg["pc"].get(str(cid))
    if ov:
        man, au = float(ov[0]), float(ov[1])
    else:
        man = cfg["pph"] * card_cd(c, tier) / 3600
        au = man * cfg["auto_pct"] / 100
    if auto:
        return au if cfg["auto_on"] else 0.0
    return man


def sp_row(sid, uid):
    return q1("SELECT * FROM sp_users WHERE sid=? AND uid=?", (sid, uid))


def add_bp(uid, sid, n):
    x("INSERT INTO sp_users(sid,uid,points,premium) VALUES(?,?,?,0) "
      "ON CONFLICT(sid,uid) DO UPDATE SET points=points+?", (sid, uid, n, n))


def set_premium(uid, sid):
    x("INSERT INTO sp_users(sid,uid,points,premium) VALUES(?,?,0,1) "
      "ON CONFLICT(sid,uid) DO UPDATE SET premium=1", (sid, uid))


def sp_level(cfg, pts):
    return sum(1 for lv in cfg["levels"] if lv["need"] <= pts)


def purge_card_from_season(cid):
    se = get_season()
    if not se:
        return
    cfg = se["cfg"]
    for lv in cfg["levels"]:
        for tr in ("free", "paid"):
            lv[tr] = [r for r in lv.get(tr, []) if not (r[0] == "card" and int(r[1]) == cid)]
    cfg["pc"].pop(str(cid), None)
    save_season(se)


def parse_emoji_id(text):
    t = text.strip()
    if t in ("-", "0", ""):
        return ""
    if not t.isdigit() or not 5 <= len(t) <= 30:
        raise ValueError("ID премиум-эмодзи — это число (обычно 19 цифр). Чтобы убрать — отправьте «-»")
    return t


def parse_rewards(s):
    """'coins 500, shards 10, card 1001' → [[тип, кол-во], ...]. '-' — без награды."""
    s = s.strip()
    if s.lower() in ("", "-", "нет", "none"):
        return []
    out = []
    for part in s.split(","):
        bits = part.split()
        if len(bits) != 2:
            raise ValueError(f"Награда «{part.strip()}»: нужен формат «тип количество»")
        k = bits[0].lower()
        try:
            a = float(bits[1].replace(",", "."))
        except ValueError:
            raise ValueError(f"Награда «{part.strip()}»: количество должно быть числом")
        if a <= 0:
            raise ValueError(f"Награда «{part.strip()}»: количество должно быть больше нуля")
        if k in ("coins", "xp", "shards"):
            a = int(a)
        elif k == "card":
            a = int(a)
            if a not in CARDS:
                raise ValueError(f"Карты с ID {a} нет")
        elif k in CUR_LOWER:
            k = CUR_LOWER[k]
        else:
            raise ValueError(f"Неизвестный тип «{bits[0]}». Можно: coins, xp, shards, card и валюты (BTC, ETH…)")
        out.append([k, a])
    return out


def rew_text(rw):
    if not rw:
        return "—"
    parts = []
    for k, a in rw:
        if k == "card":
            c = CARDS.get(int(a))
            parts.append(f"{cem(c)} {esc(c['name'])}" if c else "карта удалена")
        else:
            parts.append(reward_text(k, a))
    return ", ".join(parts)


def give_rewards(uid, rw):
    out = []
    for k, a in rw:
        if k == "card":
            cid = int(a)
            c = CARDS.get(cid)
            if not c:
                continue
            if owned(uid, cid):
                x("UPDATE users SET coins=coins+? WHERE uid=?", (c["price"], uid))
                out.append(f"{esc(c['name'])} уже есть — компенсация {e('coin')} {num(c['price'])}")
            else:
                x("INSERT INTO user_cards(uid,card_id,level,ready_at,tier) VALUES(?,?,1,0,0)", (uid, cid))
                if not get_user(uid)["active_cid"]:
                    x("UPDATE users SET active_cid=? WHERE uid=?", (cid, uid))
                out.append(f"новая карта {cem(c)} <b>{esc(c['name'])}</b>")
        else:
            out.append(reward_text(k, a, uid))
    return out


def _pending(uid, se):
    cfg, sid = se["cfg"], se["sid"]
    row = sp_row(sid, uid)
    pts = row["points"] if row else 0
    prem = bool(row and row["premium"])
    lvl = sp_level(cfg, pts)
    done = {(r["level"], r["track"]) for r in q("SELECT level, track FROM sp_claims WHERE sid=? AND uid=?", (sid, uid))}
    out = []
    for i, lv in enumerate(cfg["levels"][:lvl], start=1):
        if (i, "free") not in done and lv.get("free"):
            out.append((i, "free", lv["free"]))
        if prem and (i, "paid") not in done and lv.get("paid"):
            out.append((i, "paid", lv["paid"]))
    return out


def claim_all(uid, se):
    got = []
    for i, tr, rw in _pending(uid, se):
        x("INSERT OR IGNORE INTO sp_claims(sid,uid,level,track) VALUES(?,?,?,?)", (se["sid"], uid, i, tr))
        got += give_rewards(uid, rw)
    return got


def finish_season(sid, grant):
    """Завершает сезон: очки пропадают. grant=True — игрокам выдаются все заработанные награды."""
    r = q1("SELECT * FROM seasons WHERE sid=?", (sid,))
    if not r:
        return []
    se = season_from_row(r)
    uids = [u_["uid"] for u_ in q("SELECT uid FROM sp_users WHERE sid=?", (sid,))]
    if grant:
        for uid in uids:
            claim_all(uid, se)
    x("DELETE FROM sp_claims WHERE sid=?", (sid,))
    x("DELETE FROM sp_users WHERE sid=?", (sid,))
    x("DELETE FROM seasons WHERE sid=?", (sid,))
    season_invalidate()
    return uids


async def notify_end(uids, name, grant):
    text = (f"🎫 Сезон «{esc(name)}» завершён. "
            + ("Все заработанные награды выданы, очки сезона сгорели." if grant
               else "Очки сезона сгорели, невыданные награды отменены."))
    for uid in uids:
        try:
            await BOT.send_message(uid, text)
        except Exception:
            pass
        await asyncio.sleep(0.05)


async def season_loop():
    while True:
        try:
            await asyncio.sleep(20)
            if PAUSED:
                continue
            se = get_season()
            if se and se["end"] <= time.time():
                grant = bool(se["cfg"].get("grant_on_end", True))
                uids = finish_season(se["sid"], grant)
                await notify_end(uids, se["name"], grant)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("season_loop")


def spend(uid, cur, amt):
    u = get_user(uid)
    if cur == "coins":
        if u["coins"] < amt:
            return False
        x("UPDATE users SET coins=coins-? WHERE uid=?", (int(amt), uid))
    elif cur == "shards":
        if u["shards"] < amt:
            return False
        x("UPDATE users SET shards=shards-? WHERE uid=?", (int(amt), uid))
    else:
        if bal(uid, cur) + 1e-9 < amt:
            return False
        add_bal(uid, cur, -amt)
    return True


def price_text(cfg):
    cur, p = cfg["cur"], cfg["price"]
    if cur == "stars":
        return f"{num(p)} ⭐"
    if cur == "coins":
        return f"{e('coin')} {num(p)}"
    if cur == "shards":
        return f"{e('shard')} {num(p)}"
    return f"{e(cur)} {fu(p)} {cur}"


def price_plain(cfg):
    cur, p = cfg["cur"], cfg["price"]
    if cur == "stars":
        return f"{num(p)} ⭐"
    if cur in ("coins", "shards"):
        return f"{num(p)} {'монет' if cur == 'coins' else 'осколков'}"
    return f"{fu(p)} {cur}"


# ════════════════════════════ СЕЗОН: ЭКРАНЫ ИГРОКА ════════════════════════════
def season_screen(uid, page=None, notice=""):
    se = get_season()
    if not se:
        return (f"🎫 <b>Сезон</b>\n\nСейчас нет активного сезона. Загляните позже!", [[BACK("oth")]])
    cfg, sid = se["cfg"], se["sid"]
    ico = bp_icon(cfg)
    row = sp_row(sid, uid)
    pts = row["points"] if row else 0
    prem = bool(row and row["premium"])
    lvls = cfg["levels"]
    lvl = sp_level(cfg, pts)
    done = {(r["level"], r["track"]) for r in q("SELECT level, track FROM sp_claims WHERE sid=? AND uid=?", (sid, uid))}
    nxt = f" · до следующего: {num(lvls[lvl]['need'] - pts)}" if lvl < len(lvls) else " · максимум!"
    head = [f"{ico} <b>{esc(se['name'])}</b>",
            f"{e('hg')} До конца сезона: <b>{fmt_dh(se['end'] - time.time())}</b>",
            f"{ico} {esc(cfg['bpname'])}: <b>{num(pts)}</b> · уровень <b>{lvl}/{len(lvls)}</b>{nxt}"]
    if cfg["paid"]:
        head.append("💎 Премиум-пасс: <b>куплен</b> ✅" if prem else
                    f"💎 Премиум-пасс: не куплен · цена {price_text(cfg)}")
    head.append(f"<i>По окончании сезона {esc(cfg['bpname']).lower()} сгорают.</i>")
    per = 5
    pages = max(1, math.ceil(len(lvls) / per))
    if page is None:
        page = max(lvl - 1, 0) // per
    page = min(max(page, 0), pages - 1)
    lines = []
    for i in range(page * per + 1, min(len(lvls), (page + 1) * per) + 1):
        lv = lvls[i - 1]
        reached = lv["need"] <= pts
        mf = "✅" if (i, "free") in done else ("🎁" if reached else "🔒")
        mp = "✅" if (i, "paid") in done else ("🎁" if (reached and prem) else "🔒")
        lines.append(f"<b>{i}.</b> {num(lv['need'])} {ico}\n   {mf} 🆓 {rew_text(lv['free'])}"
                     + (f"\n   {mp} 💎 {rew_text(lv['paid'])}" if cfg["paid"] else ""))
    if not lvls:
        lines.append("Уровни пока не настроены.")
    text = "\n".join(head) + f"\n\n<b>Награды</b> · стр. {page + 1}/{pages}\n" + "\n".join(lines)
    if notice:
        text = notice + "\n\n" + text
    rows = []
    n = len(_pending(uid, se))
    if n:
        rows.append([B(f"Забрать награды ({n})", "ssn_c", "bonus", "success")])
    if cfg["paid"] and not prem:
        rows.append([B(f"Купить премиум · {price_plain(cfg)}", "ssn_b", "shard", "primary")])
    if pages > 1:
        rows.append([B("‹", f"ssn:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"ssn:{(page + 1) % pages}")])
    rows.append([B("Обновить", "ssn", "🔄", "primary"), BACK("oth")])
    return text, rows


@router.callback_query(F.data == "ssn")
async def h_ssn(ev: CallbackQuery):
    t, r = season_screen(ev.from_user.id)
    await show(ev, t, r)


@router.callback_query(F.data.startswith("ssn:"))
async def h_ssn_p(ev: CallbackQuery):
    t, r = season_screen(ev.from_user.id, int(ev.data.split(":")[1]))
    await show(ev, t, r)


@router.callback_query(F.data == "ssn_c")
async def h_ssn_c(ev: CallbackQuery):
    uid = ev.from_user.id
    se = get_season()
    if not se:
        return await alert(ev, "Сезон закончился")
    got = claim_all(uid, se)
    if not got:
        return await alert(ev, "Нет доступных наград")
    notice = f"{e('ok')} <b>Награды получены:</b>\n" + "\n".join("• " + g for g in got)
    t, r = season_screen(uid, None, notice)
    await show(ev, t, r, toast="🎁 Получено")


@router.callback_query(F.data == "ssn_b")
async def h_ssn_b(ev: CallbackQuery):
    uid = ev.from_user.id
    se = get_season()
    if not se or not se["cfg"]["paid"]:
        return await alert(ev, "Платная часть недоступна")
    cfg = se["cfg"]
    row = sp_row(se["sid"], uid)
    if row and row["premium"]:
        return await alert(ev, "Премиум-пасс уже куплен")
    if cfg["cur"] == "stars":
        return await send_invoice(ev, "Премиум-пасс", f"Премиум-часть пасса «{se['name']}»",
                                  f"pass:{se['sid']}", int(cfg["price"]))
    if not spend(uid, cfg["cur"], cfg["price"]):
        return await alert(ev, "Не хватает средств для покупки")
    set_premium(uid, se["sid"])
    t, r = season_screen(uid, None, f"{e('ok')} <b>Премиум-пасс куплен!</b> Награды премиум-части доступны.")
    await show(ev, t, r, toast="💎 Куплено")


# ════════════════════════════ АДМИН: ВВОД ТЕКСТА (ОБЩИЙ) ════════════════════════════
def _pre(field, vals):
    return [[B(f"{v}", f"a:cp:{field}:{v}") for v in vals]]


ASKS = {
    "cf:name": ("✏️ <b>Название карты</b>\n\nОтправьте название (до 24 символов).", "a:cn", None),
    "cf:price": ("💰 <b>Цена карты</b>\n\nОтправьте цену в монетах целым числом, например <code>25000</code>.",
                 "a:cn", None),
    "cf:chance": ("🎯 <b>Шанс успеха</b>\n\nПроценты (5–95). Выберите или отправьте число.", "a:cn",
                  _pre("chance", [50, 60, 70, 80, 90])),
    "cf:cd": ("⏱ <b>Как часто карта майнит</b>\n\nКД в секундах (1–3600). Выберите или отправьте число.", "a:cn",
              _pre("cd", [5, 10, 30, 60, 120, 300])),
    "cf:payback": ("📈 <b>Окупаемость на Lv1</b>\n\nЗа сколько минут карта окупит свою цену при непрерывном "
                   "майнинге. Чем меньше — тем мощнее карта. Выберите или отправьте число.", "a:cn",
                   _pre("payback", [300, 600, 1000, 2000, 4000])),
    "cf:fx": ("⚗️ <b>Особенности карты</b>\n\nОтправьте строки вида <code>ключ значение</code> "
              "(через новую строку или «;»):\n"
              "<code>yield 1.3</code> — множитель добычи\n"
              "<code>chance 0.05</code> — прибавка к шансу (−0.5…0.5)\n"
              "<code>xp 1.4</code> — множитель опыта\n"
              "<code>crit 0.1</code> — шанс тройной добычи\n"
              "<code>gold 0.2</code> — доля добычи монетами\n"
              "<code>drop 2</code> — множитель шанса редких находок\n"
              "<code>fail 0.5</code> — доля награды при неудаче\n"
              "<code>nodrop</code> — не находит редкие ресурсы\n"
              "<code>clear</code> — убрать все особенности\n\nПример: <code>yield 1.3; chance -0.05</code>",
              "a:cn", None),
    "cf:emoji": ("🎨 <b>Эмодзи карты</b>\n\nОтправьте ID премиум-эмодзи (число). Чтобы вернуть стандартное — «-».",
                 "a:cn", None),
    "szc:7": ("🎫 <b>Новый сезон · 1 неделя</b>\n\nОтправьте название сезона.", "a:szn", None),
    "szc:30": ("🎫 <b>Новый сезон · 1 месяц</b>\n\nОтправьте название сезона.", "a:szn", None),
    "szc:182": ("🎫 <b>Новый сезон · полгода</b>\n\nОтправьте название сезона.", "a:szn", None),
    "szc:365": ("🎫 <b>Новый сезон · 1 год</b>\n\nОтправьте название сезона.", "a:szn", None),
    "szc2": ("🎫 <b>Свой срок</b>\n\nОтправьте: <code>дней название</code>\nПример: <code>45 Летний сезон</code>",
             "a:szn", None),
    "sf:emoji": ("🎫 <b>Эмодзи очков сезона</b>\n\nОтправьте ID премиум-эмодзи (число). Чтобы убрать — «-».",
                 "a:sz", None),
    "sf:bpname": ("✏️ <b>Название очков</b>\n\nНапример: <code>Очки сезона</code> (до 20 символов).", "a:sz", None),
    "sf:extend": ("⏳ <b>Продлить сезон</b>\n\nНа сколько дней продлить (1–365)?", "a:sz", None),
    "sf:pph": ("⏱ <b>Очков в час</b>\n\nСколько очков в час приносит любая карта при непрерывном ручном майнинге. "
               "Число (можно дробное). За цикл очки считаются по КД карты, дробные выпадают вероятностно.",
               "a:szp:0", None),
    "sf:autopct": ("🤖 <b>Очки авто-майнинга</b>\n\nСколько процентов от ручных очков даёт авто-майнинг "
                   "(0–1000). Например <code>50</code> — вдвое меньше.", "a:szp:0", None),
    "sf:pc": ("✎ <b>Очки для конкретной карты</b>\n\nОтправьте: <code>ID ручные авто</code>\n"
              "Пример: <code>5 3 1</code> — карта №5 даёт 3 очка за ручной цикл и 1 за авто-цикл "
              "(авто работает, только если включён в настройках).\n"
              "Убрать своё значение: <code>5 -</code>", "a:szp:0", None),
    "sf:lv": ("✏️ <b>Уровень пасса</b>\n\nОтправьте: <code>номер | очков всего | бесплатная | платная</code>\n"
              "Очки — накопительно (сколько нужно набрать до этого уровня). Номер на 1 больше последнего — "
              "добавит новый уровень.\n"
              "Награды через запятую: <code>coins 500, shards 5, xp 200, BTC 0.5, card 1001</code> или «-».\n\n"
              "Пример: <code>3 | 450 | coins 300 | card 1001, shards 10</code>", "a:szl:0", None),
    "sf:lvdel": ("🗑 <b>Удалить уровень</b>\n\nОтправьте номер уровня. Следующие уровни сдвинутся.", "a:szl:0", None),
    "sf:gen": ("⚙️ <b>Сгенерировать уровни</b>\n\nОтправьте: <code>количество база шаг</code>\n"
               "Очков на 1-й уровень = база, на каждый следующий больше на шаг.\n"
               "Пример: <code>30 100 25</code>. Награды заполнятся примерно (монеты) — потом их можно изменить.\n"
               "⚠️ Текущие уровни будут заменены.", "a:szl:0", None),
    "sf:paid": ("💎 <b>Цена платной части</b>\n\nОтправьте: <code>цена валюта</code>\n"
                "Валюта: <code>stars</code> (⭐), <code>coins</code>, <code>shards</code> или любая игровая валюта.\n"
                "Примеры: <code>100 stars</code> · <code>50000 coins</code> · <code>20 shards</code> · "
                "<code>3 Нефрит</code>", "a:szpd", None),
}


def _num(sv, lo=None, hi=None):
    v = float(str(sv).strip().replace(",", ".").replace(" ", ""))
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ValueError(f"Допустимо от {lo} до {hi}")
    return v


def apply_fx(fx, text):
    t = text.strip().lower()
    if t in ("clear", "сброс", "-"):
        return {}
    out = dict(fx)
    for part in t.replace(";", "\n").splitlines():
        bits = part.split()
        if not bits:
            continue
        k = bits[0]
        if k == "nodrop":
            if len(bits) > 1 and bits[1] in ("0", "нет", "off"):
                out.pop("nodrop", None)
            else:
                out["nodrop"] = True
            continue
        if k not in FX_KEYS or len(bits) < 2:
            raise ValueError(f"Не понял «{part.strip()}». Ключи: " + ", ".join(list(FX_KEYS) + ["nodrop"]))
        v = float(bits[1].replace(",", "."))
        lo, hi = FX_KEYS[k]
        if not lo <= v <= hi:
            raise ValueError(f"{k}: допустимо от {lo} до {hi}")
        neutral = 1 if k in ("yield", "xp", "drop") else 0
        if k == "fail":
            neutral = FAIL_SHARE
        if v == neutral:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def admin_input(act, text, aid):
    """Разбирает текст админа. Возвращает (True, (текст, кнопки)) или (False, сообщение об ошибке)."""
    text = text.strip()
    try:
        if act.startswith("cf:"):
            d = DRAFT.setdefault(aid, new_draft())
            f = act[3:]
            if f == "name":
                if not text or len(text) > 24:
                    raise ValueError("Название — от 1 до 24 символов")
                d["name"] = text
            elif f == "price":
                d["price"] = int(_num(text, 1, 10 ** 12))
            elif f == "chance":
                d["chance"] = int(_num(text, 5, 95))
            elif f == "cd":
                d["cd"] = _num(text, 1, 3600)
            elif f == "payback":
                d["payback"] = _num(text, 10, 100000)
            elif f == "fx":
                d["fx"] = apply_fx(d["fx"], text)
            elif f == "emoji":
                d["emoji"] = parse_emoji_id(text)
            return True, cardnew_screen(aid, f"{e('ok')} Сохранено")

        if act.startswith("szc:") or act == "szc2":
            if act == "szc2":
                days_s, _, name = text.partition(" ")
                days = int(days_s)
            else:
                days, name = int(act.split(":")[1]), text
            name = name.strip()
            if not 1 <= days <= 730:
                raise ValueError("Срок: от 1 до 730 дней")
            if not name or len(name) > 40:
                raise ValueError("Название сезона — от 1 до 40 символов")
            if get_season():
                raise ValueError("Сезон уже идёт")
            create_season(name, days)
            return True, sz_screen(f"{e('ok')} Сезон создан. Настройте очки, уровни и награды.")

        se = get_season()
        if not se:
            raise ValueError("Активного сезона нет")
        cfg = se["cfg"]
        scr = lambda: sz_screen(f"{e('ok')} Сохранено")
        if act == "sf:emoji":
            cfg["emoji"] = parse_emoji_id(text)
        elif act == "sf:bpname":
            if not text or len(text) > 20:
                raise ValueError("Название — от 1 до 20 символов")
            cfg["bpname"] = text
        elif act == "sf:extend":
            se["end"] += int(_num(text, 1, 365)) * 86400
        elif act == "sf:pph":
            cfg["pph"] = _num(text, 0, 100000)
            scr = lambda: szp_screen(0, f"{e('ok')} Сохранено")
        elif act == "sf:autopct":
            cfg["auto_pct"] = _num(text, 0, 1000)
            scr = lambda: szp_screen(0, f"{e('ok')} Сохранено")
        elif act == "sf:pc":
            bits = text.split()
            cid = int(bits[0])
            if cid not in CARDS:
                raise ValueError(f"Карты с ID {cid} нет")
            if len(bits) == 2 and bits[1] == "-":
                cfg["pc"].pop(str(cid), None)
            elif len(bits) == 3:
                cfg["pc"][str(cid)] = [_num(bits[1], 0, 100000), _num(bits[2], 0, 100000)]
            else:
                raise ValueError("Формат: ID ручные авто — или: ID -")
            scr = lambda: szp_screen(0, f"{e('ok')} Сохранено")
        elif act == "sf:lv":
            parts = [p.strip() for p in text.split("|")]
            if len(parts) != 4:
                raise ValueError("Формат: номер | очки | бесплатная | платная")
            lv = cfg["levels"]
            n = int(parts[0])
            if not 1 <= n <= len(lv) + 1:
                raise ValueError(f"Номер уровня: от 1 до {len(lv) + 1}")
            need = int(_num(parts[1], 0, 10 ** 9))
            prev = lv[n - 2]["need"] if n >= 2 else 0
            nxt = lv[n]["need"] if n < len(lv) else None
            if need < prev or (nxt is not None and need > nxt):
                raise ValueError(f"Очков должно быть от {prev}" + (f" до {nxt}" if nxt is not None else ""))
            item = dict(need=need, free=parse_rewards(parts[2]), paid=parse_rewards(parts[3]))
            if n == len(lv) + 1:
                lv.append(item)
            else:
                lv[n - 1] = item
            scr = lambda: szl_screen(max(0, (n - 1) // 6), f"{e('ok')} Уровень {n} сохранён")
        elif act == "sf:lvdel":
            n = int(text)
            if not 1 <= n <= len(cfg["levels"]):
                raise ValueError("Такого уровня нет")
            cfg["levels"].pop(n - 1)
            x("DELETE FROM sp_claims WHERE sid=? AND level>=?", (se["sid"], n))
            scr = lambda: szl_screen(0, f"{e('ok')} Уровень удалён")
        elif act == "sf:gen":
            bits = text.split()
            cnt = int(bits[0])
            base, step = _num(bits[1], 1, 10 ** 7), _num(bits[2], 0, 10 ** 7)
            if not 1 <= cnt <= 200:
                raise ValueError("Уровней: от 1 до 200")
            levels, tot = [], 0.0
            for i in range(1, cnt + 1):
                tot += base + step * (i - 1)
                levels.append(dict(need=int(tot), free=[["coins", 100 * i]],
                                   paid=[["coins", 250 * i]] + ([["shards", 5]] if i % 5 == 0 else [])))
            cfg["levels"] = levels
            x("DELETE FROM sp_claims WHERE sid=?", (se["sid"],))
            scr = lambda: szl_screen(0, f"{e('ok')} Создано уровней: {cnt}. Награды можно менять.")
        elif act == "sf:paid":
            bits = text.split()
            if len(bits) != 2:
                raise ValueError("Формат: цена валюта")
            cur = bits[1].lower()
            amt = _num(bits[0], 0.0001, 10 ** 12)
            if cur in ("stars", "coins", "shards"):
                amt = int(amt)
                if amt < 1:
                    raise ValueError("Цена должна быть не меньше 1")
            elif cur in CUR_LOWER:
                cur = CUR_LOWER[cur]
            else:
                raise ValueError("Валюта: stars, coins, shards или название игровой валюты")
            cfg["price"], cfg["cur"] = amt, cur
            scr = lambda: szpd_screen(f"{e('ok')} Сохранено")
        else:
            raise ValueError("Неизвестное действие")
        save_season(se)
        return True, scr()
    except ValueError as ex:
        msg = str(ex)
        if "literal" in msg or "convert" in msg:
            msg = "Неверный формат числа"
        return False, msg
    except (IndexError, KeyError):
        return False, "Неверный формат"


@ar.message(S.a_in, F.text)
async def a_input(m: Message, state: FSMContext):
    data = await state.get_data()
    await kill(m)
    ok, res = admin_input(data["act"], m.text, m.from_user.id)
    if ok:
        await state.clear()
        t, r = res
        await edit_prompt(data, t, r)
    else:
        await edit_prompt(data, f"{e('no')} {esc(res)}\n\nПопробуйте ещё раз или вернитесь назад.",
                          [[BACK(data["back"])]])


@ar.callback_query(F.data.startswith("a:ask:"))
async def a_ask(ev: CallbackQuery, state: FSMContext):
    act = ev.data[len("a:ask:"):]
    d = ASKS.get(act)
    if not d:
        return await ev.answer()
    prompt, back, extra = d
    rows = [list(r) for r in (extra or [])] + [[BACK(back)]]
    await show(ev, prompt, rows)
    await state.set_state(S.a_in)
    await state.update_data(cid=ev.message.chat.id, mid=ev.message.message_id, act=act, back=back)


# ════════════════════════════ АДМИН: КАРТЫ ════════════════════════════
def cardnew_screen(aid, notice=""):
    d = DRAFT.setdefault(aid, new_draft())
    L = ["🛠 <b>Новая карта</b>\n",
         f"Название: <b>{esc(d['name']) or '—'}</b>",
         f"Цена: {e('coin')} <b>{num(d['price'])}</b>",
         "Добывает: " + (" + ".join(f"{e(s_)} {s_}" for s_ in d["syms"]) if d["syms"] else "<b>не выбрано</b>"),
         f"Шанс успеха: <b>{d['chance']}%</b> · Частота: <b>каждые {fmt_cd(d['cd'])}</b>",
         f"Окупаемость: <b>{d['payback']:g} мин</b> (чем меньше — тем мощнее)"]
    sc = d["shop_cat"]
    L.append("Продаётся: <b>" + (SHOP_CAT_NAMES[sc] if sc is not None else "нигде (награда / выдача)") + "</b>")
    fxt = fx_block(d["fx"])
    L.append("Особенности:\n" + fxt if fxt else "Особенности: нет")
    L.append("Эмодзи: " + (f'<tg-emoji emoji-id="{d["emoji"]}">⛏</tg-emoji> <code>{d["emoji"]}</code>'
                          if d["emoji"] else "по умолчанию"))
    if d["syms"]:
        tmp = make_custom(0, dict(d, name=d["name"] or "—"))
        L.append(f"\n≈ доход на Lv1: {e('coin')} <b>{fu(card_income(tmp, 1, 0, 0))}</b>/мин")
        L.append("≈ за цикл (Lv1): " + "; ".join(f"{fu(1.5 * tmp['pw'][s_])} {s_}" for s_ in d["syms"]))
    text = "\n".join(L)
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("Название", "a:ask:cf:name", "✏️"), B("Цена", "a:ask:cf:price", "coin")],
            [B("Добывает", "a:cn:cur", "pick", "primary"), B("Шанс", "a:ask:cf:chance", "🎯")],
            [B("Частота (КД)", "a:ask:cf:cd", "hg"), B("Окупаемость", "a:ask:cf:payback", "up")],
            [B("Где продаётся", "a:cn:shop", "coin", "primary"), B("Особенности", "a:ask:cf:fx", "⚗️")],
            [B("Эмодзи карты", "a:ask:cf:emoji", "🎨"), B("Сбросить", "a:cn:reset", "🔄", "danger")],
            [B("Создать карту", "a:cn:ok", "ok", "success")],
            [BACK("a:cards:0")]]
    return text, rows


def cardcur_screen(aid):
    d = DRAFT.setdefault(aid, new_draft())
    rows, line = [], []
    for s_, _, _ in CUR:
        on = s_ in d["syms"]
        line.append(B(("✅ " if on else "") + s_, f"a:cn:t:{s_}", s_, "success" if on else None))
        if len(line) == 2:
            rows.append(line)
            line = []
    if line:
        rows.append(line)
    rows.append([B("Готово", "a:cn", "ok", "primary")])
    return ("⛏ <b>Что добывает карта?</b>\n\nМожно выбрать несколько валют — карта будет добывать все сразу "
            "(общая мощность делится между ними)."), rows


def cardshop_screen():
    rows = [[B(n, f"a:cn:s:{i}", None, "primary")] for i, n in enumerate(SHOP_CAT_NAMES)]
    rows.append([B("Не продаётся (награда сезона / выдача)", "a:cn:s:x", "🎁")])
    rows.append([BACK("a:cn")])
    return "🏪 <b>Где продаётся карта?</b>", rows


@ar.callback_query(F.data == "a:cn")
async def a_cn(ev: CallbackQuery):
    t, r = cardnew_screen(ev.from_user.id)
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:cn:"))
async def a_cn_x(ev: CallbackQuery):
    parts = ev.data.split(":")
    act = parts[2]
    aid = ev.from_user.id
    d = DRAFT.setdefault(aid, new_draft())
    if act == "cur":
        t, r = cardcur_screen(aid)
    elif act == "t":
        s_ = parts[3]
        if s_ in d["syms"]:
            d["syms"].remove(s_)
        elif s_ in CUR_BASE:
            d["syms"].append(s_)
        t, r = cardcur_screen(aid)
    elif act == "shop":
        t, r = cardshop_screen()
    elif act == "s":
        d["shop_cat"] = None if parts[3] == "x" else int(parts[3])
        t, r = cardnew_screen(aid, f"{e('ok')} Сохранено")
    elif act == "reset":
        DRAFT[aid] = new_draft()
        t, r = cardnew_screen(aid, "Черновик сброшен")
    elif act == "ok":
        if not d["name"].strip():
            return await alert(ev, "Укажите название")
        if not d["syms"]:
            return await alert(ev, "Выберите, что добывает карта")
        cid = next_card_id()
        data = {k: d[k] for k in ("name", "price", "syms", "chance", "cd", "payback", "shop_cat", "fx", "emoji")}
        x("INSERT INTO custom_cards(id,data) VALUES(?,?)", (cid, json.dumps(data, ensure_ascii=False)))
        CARDS[cid] = make_custom(cid, data)
        DRAFT.pop(aid, None)
        hint = ("" if d["shop_cat"] is not None else
                f"\n\nКарта не продаётся. Добавьте её наградой в уровень пасса: <code>card {cid}</code> "
                f"(Сезоны → Уровни) или выдайте через «Выдать → Карта».")
        t = f"{e('ok')} Карта <b>{esc(data['name'])}</b> создана · ID <code>{cid}</code>{hint}"
        r = [[B("Открыть карту", f"a:cv:{cid}", "miner")], [B("Создать ещё", "a:cn", "➕", "success")],
             [B("К картам", "a:cards:0")]]
    else:
        return await ev.answer()
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:cp:"))
async def a_cp(ev: CallbackQuery):
    _, _, field, val = ev.data.split(":")
    d = DRAFT.setdefault(ev.from_user.id, new_draft())
    if field in ("chance", "cd", "payback"):
        d[field] = int(val)
    t, r = cardnew_screen(ev.from_user.id, f"{e('ok')} Сохранено")
    await show(ev, t, r)


def cards_admin_screen(page=0):
    ids = sorted(CARDS)
    per = 8
    pages = max(1, math.ceil(len(ids) / per))
    page = min(max(page, 0), pages - 1)
    chunk = ids[page * per:(page + 1) * per]
    L = [f"{e('miner')} <b>Карты</b> · всего {len(ids)} · стр. {page + 1}/{pages}\n"]
    rows = []
    for k in chunk:
        c = CARDS[k]
        n = q1("SELECT COUNT(*) n FROM user_cards WHERE card_id=?", (k,))["n"]
        tag = "⚗️" if c["craft"] else ("🆕" if c.get("custom") else "")
        L.append(f"{k}. {esc(c['name'])} {tag} · {syms_short(c)} · владельцев: {n}")
        rows.append([B(f"{k} · {c['name']}", f"a:cv:{k}", cbtn_emo(c))])
    if pages > 1:
        rows.append([B("‹", f"a:cards:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"a:cards:{(page + 1) % pages}")])
    rows.append([B("Создать карту", "a:cn", "➕", "success")])
    rows.append([BACK("a:home")])
    return "\n".join(L), rows


def card_admin_view(cid, notice=""):
    c = CARDS.get(cid)
    if not c:
        return "Карта не найдена.", [[BACK("a:cards:0")]]
    n = q1("SELECT COUNT(*) n FROM user_cards WHERE card_id=?", (cid,))["n"]
    shop = ("крафт" if c["craft"] else (SHOP_CAT_NAMES[c["shop_cat"]] if c.get("shop") else "не продаётся"))
    fxt = fx_block(c["fx"])
    text = (f"{cem(c)} <b>{esc(c['name'])}</b> · ID <code>{cid}</code>\n\n"
            f"Добывает: {syms_text(c)}\nЦена: {e('coin')} {num(c['price'])}\n"
            f"Шанс: {int(c['chance'] * 100)}% · {cd_text(cid)}\nПродаётся: {shop}\n"
            f"Эмодзи: {c['emoji'] or 'по умолчанию'}\nВладельцев: <b>{n}</b>"
            + (f"\n\n{fxt}" if fxt else ""))
    if notice:
        text = notice + "\n\n" + text
    return text, [[B("Удалить карту", f"a:cd:{cid}", "no", "danger")], [BACK("a:cards:0")]]


@ar.callback_query(F.data.startswith("a:cards:"))
async def a_cards(ev: CallbackQuery):
    t, r = cards_admin_screen(int(ev.data.split(":")[2]))
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:cv:"))
async def a_cv(ev: CallbackQuery):
    t, r = card_admin_view(int(ev.data.split(":")[2]))
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:cd:"))
async def a_cd(ev: CallbackQuery):
    cid = int(ev.data.split(":")[2])
    c = CARDS.get(cid)
    if not c:
        return await alert(ev, "Карта не найдена")
    n = q1("SELECT COUNT(*) n FROM user_cards WHERE card_id=?", (cid,))["n"]
    if c["craft"]:
        back = " + ".join(f"{e(s_)} {num(n_)}" for s_, n_ in CRAFT_TIERS[c["grade"]]["cost"].items())
        what = f"каждому владельцу вернутся ресурсы крафта: {back}"
    else:
        what = f"каждому владельцу вернётся {e('coin')} <b>{num(c['price'])}</b> (цена карты)"
    text = (f"⚠️ <b>Удалить карту «{esc(c['name'])}»?</b>\n\nВладельцев: <b>{n}</b>.\n"
            f"Карта пропадёт у всех, {what}. Если карта стояла наградой в пассе — награда уберётся. "
            f"Это необратимо.")
    await show(ev, text, [[B("Да, удалить", f"a:cdy:{cid}", "no", "danger"), BACK(f"a:cv:{cid}")]])


@ar.callback_query(F.data.startswith("a:cdy:"))
async def a_cdy(ev: CallbackQuery):
    cid = int(ev.data.split(":")[2])
    c = CARDS.get(cid)
    if not c:
        return await alert(ev, "Карта уже удалена")
    name = c["name"]
    owners, refund = delete_card(cid)
    await show(ev, f"{e('ok')} Карта «{esc(name)}» удалена. Владельцев: {len(owners)}"
                   + (f" · возврат каждому: {refund}" if owners else ""), [[BACK("a:cards:0")]])
    for uid in owners:
        try:
            await BOT.send_message(uid, f"🗑 Карта <b>{esc(name)}</b> удалена администрацией. "
                                        f"Вам возвращено: {refund}")
        except Exception:
            pass
        await asyncio.sleep(0.04)


# ════════════════════════════ АДМИН: СЕЗОНЫ ════════════════════════════
def sz_screen(notice=""):
    se = get_season()
    if not se:
        text = ("🎫 <b>Сезоны</b>\n\nАктивного сезона нет. Создайте сезон — игроки будут копить очки за майнинг "
                "и забирать награды по уровням пасса. Очки, уровни, награды и платную часть настраиваете после "
                "создания.")
        if notice:
            text = notice + "\n\n" + text
        return text, [[B("Создать сезон", "a:szn", "➕", "success")], [BACK("a:home")]]
    cfg = se["cfg"]
    ico = bp_icon(cfg)
    st = q1("SELECT COUNT(*) n, COALESCE(SUM(premium),0) p FROM sp_users WHERE sid=?", (se["sid"],))
    lv = cfg["levels"]
    paid = f"включена · {price_text(cfg)}" if cfg["paid"] else "выключена"
    text = (f"{ico} <b>Сезон «{esc(se['name'])}»</b>\n\n"
            f"{e('hg')} До конца: <b>{fmt_dh(se['end'] - time.time())}</b> (до {ts_str(se['end'])})\n"
            f"Участников: <b>{st['n']}</b> · с премиумом: <b>{st['p']}</b>\n"
            f"Валюта пасса: {ico} «{esc(cfg['bpname'])}» · эмодзи: {cfg['emoji'] or 'по умолчанию'}\n"
            f"Уровней: <b>{len(lv)}</b>" + (f" · до {num(lv[-1]['need'])} очков" if lv else "") + "\n"
            f"Платная часть: <b>{paid}</b>\n"
            f"Очки: <b>{fpts(cfg['pph'])}</b>/час · авто-майнинг: "
            + (f"<b>{fpts(cfg['auto_pct'])}%</b>" if cfg["auto_on"] else "<b>без очков</b>") + "\n"
            f"В конце сезона награды: <b>{'выдаются автоматически' if cfg['grant_on_end'] else 'не выдаются'}</b>\n"
            f"<i>После окончания очки сезона сгорают.</i>")
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("Очки за майнинг", "a:szp:0", "🎯", "primary"), B("Уровни и награды", "a:szl:0", "up", "primary")],
            [B("Платная часть", "a:szpd", "shard", "primary")],
            [B("Эмодзи очков", "a:ask:sf:emoji", bp_emo(cfg)), B("Название очков", "a:ask:sf:bpname", "✏️")],
            [B("Продлить", "a:ask:sf:extend", "hg"),
             B(f"Награды в конце: {'ВКЛ' if cfg['grant_on_end'] else 'выкл'}", "a:szt:grant", "🎁")],
            [B("Завершить / удалить сезон", "a:szend", "no", "danger")],
            [BACK("a:home")]]
    return text, rows


def szp_screen(page=0, notice=""):
    se = get_season()
    if not se:
        return sz_screen()
    cfg = se["cfg"]
    ico = bp_icon(cfg)
    ids = sorted(CARDS)
    per = 8
    pages = max(1, math.ceil(len(ids) / per))
    page = min(max(page, 0), pages - 1)
    chunk = ids[page * per:(page + 1) * per]
    L = [f"{ico} <b>Очки за майнинг</b>\n",
         f"Базово: <b>{fpts(cfg['pph'])}</b> очков в час на любой карте. У быстрых карт очков за цикл меньше, "
         f"у медленных больше — в час выходит поровну. Дробные значения выпадают вероятностно.",
         "Авто-майнинг: " + (f"<b>даёт очки</b>, {fpts(cfg['auto_pct'])}% от ручных" if cfg["auto_on"]
                             else "<b>очки не даёт</b>"),
         f"Свои значения у карт: <b>{len(cfg['pc'])}</b> (✎)\n",
         "<b>Очков за цикл (Lv1):</b>"]
    for k in chunk:
        c = CARDS[k]
        m = card_points(cfg, k, False)
        a = card_points(cfg, k, True)
        mark = "✎ " if str(k) in cfg["pc"] else ""
        L.append(f"{mark}{k}. {esc(c['name'])} · КД {fmt_cd(c['cd'])} · вручную <b>{fpts(m)}</b> · авто <b>"
                 + (fpts(a) if cfg["auto_on"] else "—") + "</b>")
    text = "\n".join(L)
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("Очков в час", "a:ask:sf:pph", "hg"),
             B(f"Авто: {'ВКЛ' if cfg['auto_on'] else 'выкл'}", "a:szt:auto", "miner", "success" if cfg["auto_on"] else None)],
            [B("Процент для авто", "a:ask:sf:autopct", "🤖"), B("Своё для карты", "a:ask:sf:pc", "✎")],
            [B("Сбросить свои значения", "a:szt:pcclr", "🔄", "danger")]]
    if pages > 1:
        rows.append([B("‹", f"a:szp:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"a:szp:{(page + 1) % pages}")])
    rows.append([BACK("a:sz")])
    return text, rows


def szl_screen(page=0, notice=""):
    se = get_season()
    if not se:
        return sz_screen()
    cfg = se["cfg"]
    ico = bp_icon(cfg)
    lv = cfg["levels"]
    per = 6
    pages = max(1, math.ceil(len(lv) / per))
    page = min(max(page, 0), pages - 1)
    L = [f"{ico} <b>Уровни и награды</b> · стр. {page + 1}/{pages}\n"]
    for i in range(page * per + 1, min(len(lv), (page + 1) * per) + 1):
        it = lv[i - 1]
        L.append(f"<b>{i}.</b> {num(it['need'])} {ico}\n   🆓 {rew_text(it['free'])}\n   💎 {rew_text(it['paid'])}")
    if not lv:
        L.append("Уровней пока нет. Добавьте вручную или сгенерируйте.")
    text = "\n".join(L)
    if notice:
        text = notice + "\n\n" + text
    rows = [[B("Изменить / добавить", "a:ask:sf:lv", "✏️", "primary"), B("Удалить", "a:ask:sf:lvdel", "🗑")],
            [B("Сгенерировать", "a:ask:sf:gen", "⚙️"), B("Очистить все", "a:szt:lvclr", "no", "danger")]]
    if pages > 1:
        rows.append([B("‹", f"a:szl:{(page - 1) % pages}"), B(f"{page + 1}/{pages}", "noop"),
                     B("›", f"a:szl:{(page + 1) % pages}")])
    rows.append([BACK("a:sz")])
    return text, rows


def szpd_screen(notice=""):
    se = get_season()
    if not se:
        return sz_screen()
    cfg = se["cfg"]
    n = q1("SELECT COALESCE(SUM(premium),0) p FROM sp_users WHERE sid=?", (se["sid"],))["p"]
    text = (f"💎 <b>Платная часть пасса</b>\n\nСтатус: <b>{'включена' if cfg['paid'] else 'выключена'}</b>\n"
            f"Цена: <b>{price_text(cfg)}</b>\nКупили: <b>{n}</b>\n\n"
            f"Платная часть открывает вторую награду на каждом уровне (колонка «платная» в уровнях). "
            f"Купить можно за ⭐ Telegram Stars, монеты, осколки или любую игровую валюту.")
    if notice:
        text = notice + "\n\n" + text
    rows = [[B(f"Платная часть: {'ВКЛ' if cfg['paid'] else 'выкл'}", "a:szt:paid", "💎",
               "success" if cfg["paid"] else None)],
            [B("Цена и валюта", "a:ask:sf:paid", "coin", "primary")],
            [BACK("a:sz")]]
    return text, rows


@ar.callback_query(F.data == "a:sz")
async def a_sz(ev: CallbackQuery):
    t, r = sz_screen()
    await show(ev, t, r)


@ar.callback_query(F.data == "a:szn")
async def a_szn(ev: CallbackQuery):
    if get_season():
        return await alert(ev, "Сезон уже идёт. Сначала завершите его.")
    rows = [[B("Неделя", "a:ask:szc:7", "hg", "primary"), B("Месяц", "a:ask:szc:30", "hg", "primary")],
            [B("Полгода", "a:ask:szc:182", "hg", "primary"), B("Год", "a:ask:szc:365", "hg", "primary")],
            [B("Свой срок", "a:ask:szc2", "✏️")], [BACK("a:sz")]]
    await show(ev, "🎫 <b>Новый сезон</b>\n\nВыберите длительность.", rows)


@ar.callback_query(F.data.startswith("a:szp:"))
async def a_szp(ev: CallbackQuery):
    t, r = szp_screen(int(ev.data.split(":")[2]))
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:szl:"))
async def a_szl(ev: CallbackQuery):
    t, r = szl_screen(int(ev.data.split(":")[2]))
    await show(ev, t, r)


@ar.callback_query(F.data == "a:szpd")
async def a_szpd(ev: CallbackQuery):
    t, r = szpd_screen()
    await show(ev, t, r)


@ar.callback_query(F.data.startswith("a:szt:"))
async def a_szt(ev: CallbackQuery):
    what = ev.data.split(":")[2]
    se = get_season()
    if not se:
        return await alert(ev, "Сезона нет")
    cfg = se["cfg"]
    if what == "auto":
        cfg["auto_on"] = not cfg["auto_on"]
        scr = lambda: szp_screen(0)
    elif what == "pcclr":
        cfg["pc"] = {}
        scr = lambda: szp_screen(0, f"{e('ok')} Свои значения сброшены")
    elif what == "grant":
        cfg["grant_on_end"] = not cfg["grant_on_end"]
        scr = lambda: sz_screen()
    elif what == "paid":
        cfg["paid"] = not cfg["paid"]
        scr = lambda: szpd_screen()
    elif what == "lvclr":
        cfg["levels"] = []
        x("DELETE FROM sp_claims WHERE sid=?", (se["sid"],))
        scr = lambda: szl_screen(0, f"{e('ok')} Все уровни удалены")
    else:
        return await ev.answer()
    save_season(se)
    t, r = scr()
    await show(ev, t, r)


@ar.callback_query(F.data == "a:szend")
async def a_szend(ev: CallbackQuery):
    se = get_season()
    if not se:
        return await alert(ev, "Сезона нет")
    n = q1("SELECT COUNT(*) n FROM sp_users WHERE sid=?", (se["sid"],))["n"]
    text = (f"⚠️ <b>Завершить сезон «{esc(se['name'])}»?</b>\n\nУчастников: <b>{n}</b>. Очки сезона у всех сгорят.\n\n"
            f"• <b>Выдать награды</b> — каждому игроку автоматически выдадутся все награды, которые он уже "
            f"заработал (с учётом платной части).\n"
            f"• <b>Без наград</b> — сезон просто удаляется, невыданное сгорает.")
    await show(ev, text, [[B("Завершить и выдать награды", "a:szfin:1", "bonus", "success")],
                          [B("Удалить без наград", "a:szfin:0", "no", "danger")], [BACK("a:sz")]])


@ar.callback_query(F.data.startswith("a:szfin:"))
async def a_szfin(ev: CallbackQuery):
    grant = ev.data.split(":")[2] == "1"
    se = get_season()
    if not se:
        return await alert(ev, "Сезона нет")
    name = se["name"]
    uids = finish_season(se["sid"], grant)
    await show(ev, f"{e('ok')} Сезон «{esc(name)}» завершён. Участников: {len(uids)}. "
                   + ("Награды выданы." if grant else "Награды не выдавались."), [[B("К сезонам", "a:sz", "🎫")]])
    await notify_end(uids, name, grant)


# ════════════════════════════ ЗАПУСК ════════════════════════════
BG_TASKS = []


async def main():
    global BOT, BOT_USERNAME, PAUSED
    if not BOT_TOKEN:
        raise SystemExit("Не задан токен: переменная окружения BOT_TOKEN (или BOT_TOCEN)")
    init_db()
    load_custom_cards()
    PAUSED = meta_get("paused", "0") == "1"
    recover_downtime()
    meta_set("hb", time.time())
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
    for coro in (rate_loop(), auto_loop(), heartbeat_loop(), remind_loop(), season_loop()):
        BG_TASKS.append(asyncio.create_task(coro))
    await BOT.delete_webhook(drop_pending_updates=True)
    me = await BOT.get_me()
    BOT_USERNAME = me.username
    log.info("Бот @%s запущен%s", me.username, " (на паузе)" if PAUSED else "")
    await dp.start_polling(BOT, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
