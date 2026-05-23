"""Ручной ввод натальной карты — меню из 7 блоков + вставка текста.

UX: /setup_natal открывает меню. Каждый блок — кнопка. Жмёшь блок →
бот даёт шаблон → ты вставляешь весь блок одним сообщением (копипастом
с источника), бот парсит и помечает блок ✅. Заполнять в любом порядке.
Уже сохранённая карта подгружается в черновик — можно править один блок.

Парсеры заточены под реальный формат источника:
  Солнце:
  Знак: Весы
  Дом: 11
  Градус: 13°39′12″
Строки-разделители «━━━…», заголовки секций и «(R)» (ретроград)
игнорируются. Куспиды: «1 дом: Скорпион 27°36′50″». Аспекты —
сгруппированы по точке, символами (☌ ☍ △ ⚹ □), без орбисов.

Блоки:
  1. Основные данные (дата/время/город)
  2. Планеты + узлы/Лилит/Селена/Хирон (знак, дом, градус)
  3. Оси карты (Асцендент/Десцендент/MC/IC)
  4. Куспиды 12 домов
  5. Управители домов (опц.)
  6. Аспекты
  7. Стихии и кресты — авто из 10 планет (только просмотр)
"""

import logging
import re
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)
from astro import (
    SIGNS, normalize_sign, sign_degree_to_absolute,
    element_cross_distribution,
)
from db import (
    save_natal_chart, save_natal_aspects, save_natal_axes,
    save_natal_houses, save_natal_rulers, save_birth_data,
    get_natal_chart, get_natal_aspects, get_natal_axes,
    get_natal_houses, get_natal_rulers, get_birth_data,
)

logger = logging.getLogger(__name__)

STATE_MENU, STATE_AWAIT_BLOCK = range(2)

# 10 классических планет — обязательны, по ним считаются стихии/кресты.
CORE_PLANETS = [
    "Солнце", "Луна", "Меркурий", "Венера", "Марс",
    "Юпитер", "Сатурн", "Уран", "Нептун", "Плутон",
]
# Доп. точки — храним и учитываем в транзитах, но не в стихиях/крестах.
EXTRA_POINTS = ["Северный узел", "Южный узел", "Лилит", "Селена", "Хирон"]

# Канонизация имён точек (включая алиасы из разных источников).
_POINT_ALIASES = {p.lower(): p for p in CORE_PLANETS + EXTRA_POINTS}
_POINT_ALIASES.update({
    "сев. узел": "Северный узел", "сев узел": "Северный узел",
    "северный лунный узел": "Северный узел", "раху": "Северный узел",
    "юж. узел": "Южный узел", "юж узел": "Южный узел",
    "южный лунный узел": "Южный узел", "кету": "Южный узел",
    "лилит (чёрная луна)": "Лилит", "чёрная луна": "Лилит",
    "черная луна": "Лилит", "lilith": "Лилит",
    "селена (белая луна)": "Селена", "белая луна": "Селена",
    "хирон (chiron)": "Хирон", "chiron": "Хирон",
})
# Имена, на которые может ссылаться аспект (точки + оси).
_ASPECT_TARGETS = dict(_POINT_ALIASES)
for _a in ("asc", "асцендент", "асц", "as"):
    _ASPECT_TARGETS[_a] = "ASC"
for _a in ("desc", "десцендент", "дсц", "ds"):
    _ASPECT_TARGETS[_a] = "DESC"
for _a in ("mc", "мс", "середина неба", "зенит"):
    _ASPECT_TARGETS[_a] = "MC"
for _a in ("ic", "iс", "имум", "надир"):
    _ASPECT_TARGETS[_a] = "IC"

AXIS_ALIASES = {
    "asc": "ASC", "асц": "ASC", "асцендент": "ASC", "as": "ASC",
    "desc": "DESC", "дсц": "DESC", "десцендент": "DESC", "ds": "DESC",
    "mc": "MC", "мс": "MC", "середина неба": "MC", "зенит": "MC",
    "ic": "IC", "iс": "IC", "имум": "IC", "надир": "IC",
}

ASPECT_SYMBOLS = {
    "☌": "соединение", "☍": "оппозиция", "△": "трин", "▵": "трин",
    "⚹": "секстиль", "✶": "секстиль", "∗": "секстиль", "*": "секстиль",
    "□": "квадрат", "▢": "квадрат", "◻": "квадрат", "◽": "квадрат",
}
VALID_ASPECTS = {"соединение", "оппозиция", "трин", "секстиль", "квадрат"}


# ────────────────────────── парс-хелперы ──────────────────────────

def _parse_degree(s: str) -> float:
    """«13°39′12″» / «12.57» / «12,57» / «29°18′44″ (R)» → градус 0–29.99.
    Поддержаны градус/минута/секунда (°, ′/', ″/\"). «(R)» отбрасывается."""
    s = re.sub(r"\(?\s*[rR]\s*\)?\s*$", "", s.strip())  # ретроград-маркер
    s = s.replace(",", ".")
    has_dms = bool(re.search(r"[°'′´″\"]", s))
    nums = re.findall(r"\d+(?:\.\d+)?", s)
    if not nums:
        raise ValueError(f"не вижу градус в «{s}»")
    deg = float(nums[0])
    if has_dms:
        if len(nums) >= 2:
            deg += float(nums[1]) / 60.0
        if len(nums) >= 3:
            deg += float(nums[2]) / 3600.0
    if not (0 <= deg < 30):
        raise ValueError(f"градус {deg:.2f} вне диапазона 0–29.99")
    return round(deg, 4)


def _norm_point(name: str) -> str:
    key = name.strip().lower().rstrip(":").strip()
    if key in _POINT_ALIASES:
        return _POINT_ALIASES[key]
    raise ValueError(f"неизвестная точка «{name}»")


def _is_noise(line: str) -> bool:
    """Строки-разделители и заголовки секций — пропускаем."""
    if not line:
        return True
    if re.fullmatch(r"[━—–\-=_·•*\s]+", line):
        return True
    up = line.strip().rstrip(":").upper()
    return up in {
        "ОСНОВНЫЕ ПЛАНЕТЫ", "ЛУННЫЕ УЗЛЫ", "ДОПОЛНИТЕЛЬНЫЕ ТОЧКИ",
        "ОСИ КАРТЫ", "КУСПИДЫ ДОМОВ", "ОСНОВНЫЕ АСПЕКТЫ",
        "УПРАВИТЕЛИ ДОМОВ", "ОСНОВНЫЕ ДАННЫЕ",
    }


def _parse_point_blocks(text: str, need_house: bool, name_norm):
    """Многострочные записи вида:
        Имя:
        Знак: Весы
        Дом: 11           (если need_house)
        Градус: 13°39′12″
    name_norm — функция канонизации имени (бросает ValueError если не та точка).
    Возвращает (records: dict, errors: list)."""
    records, errors = {}, []
    cur = None
    buf = {}

    def flush():
        if cur is None:
            return
        if "sign" not in buf or "deg" not in buf:
            errors.append(f"{cur}: не хватает знака или градуса")
            return
        if need_house and "house" not in buf:
            errors.append(f"{cur}: не указан дом")
            return
        rec = {
            "sign": buf["sign"],
            "degree_in_sign": buf["deg"],
            "degree": sign_degree_to_absolute(buf["sign"], buf["deg"]),
        }
        if need_house:
            rec["house"] = buf["house"]
        records[cur] = rec

    for raw in text.splitlines():
        line = raw.strip()
        if _is_noise(line):
            continue
        m_field = re.match(r"(?i)^(знак|дом|градус)\s*:\s*(.+)$", line)
        if m_field and cur is not None:
            field, val = m_field.group(1).lower(), m_field.group(2).strip()
            try:
                if field == "знак":
                    buf["sign"] = normalize_sign(val)
                elif field == "градус":
                    buf["deg"] = _parse_degree(val)
                elif field == "дом":
                    h = int(re.sub(r"\D", "", val))
                    if not (1 <= h <= 12):
                        raise ValueError("дом 1–12")
                    buf["house"] = h
            except ValueError as e:
                errors.append(f"{cur} ({field}): {e}")
            continue
        # строка-заголовок записи «Имя:» (допускаем хвост после имени)
        candidate = line.rstrip(":").strip()
        try:
            canon = name_norm(candidate)
        except ValueError:
            continue  # чужая строка — игнор (терпимость к лишнему тексту)
        flush()
        cur, buf = canon, {}
    flush()
    return records, errors


# ────────────── парсеры блоков ──────────────

def parse_birth(text: str) -> dict:
    """«Дата рождения: 07.10.2003» / «Время рождения: 12:15» /
    «Город рождения: Москва». Либо просто 3 строки."""
    birth = {"date": "", "time": "", "city": ""}
    lines = [l.strip() for l in text.splitlines()
             if l.strip() and not _is_noise(l.strip())]
    keyed = False
    for l in lines:
        m = re.match(r"(?i)^\s*(дата|время|город)[^:]*:\s*(.+)$", l)
        if m:
            keyed = True
            k = {"дата": "date", "время": "time", "город": "city"}[m.group(1).lower()]
            birth[k] = m.group(2).strip()
    if not keyed:
        if len(lines) >= 1:
            birth["date"] = lines[0]
        if len(lines) >= 2:
            birth["time"] = lines[1]
        if len(lines) >= 3:
            birth["city"] = " ".join(lines[2:])
    if not any(birth.values()):
        raise ValueError("пусто — введи хотя бы дату рождения")
    return birth


def parse_planets(text: str) -> dict:
    """Планеты + узлы/Лилит/Селена/Хирон (многострочный формат).
    Можно вставить целиком секции ПЛАНЕТЫ + УЗЛЫ + ДОП.ТОЧКИ —
    лишние строки и заголовки парсер игнорирует."""
    recs, errors = _parse_point_blocks(text, need_house=True, name_norm=_norm_point)
    missing = [p for p in CORE_PLANETS if p not in recs]
    if missing:
        errors.append("не введены планеты: " + ", ".join(missing))
    if errors:
        raise ValueError("\n".join(errors))
    return recs


def parse_axes(text: str) -> dict:
    """Оси: Асцендент/Десцендент/MC/IC (многострочно, без дома).
    Если дана только ASC/MC — противоположная достроится."""
    def axis_norm(name):
        a = AXIS_ALIASES.get(name.strip().lower())
        if not a:
            raise ValueError(f"не ось: {name}")
        return a
    recs, errors = _parse_point_blocks(text, need_house=False, name_norm=axis_norm)
    if errors:
        raise ValueError("\n".join(errors))
    if not recs:
        raise ValueError("ни одной оси не распознано (нужны Асцендент/MC/…)")
    for a, b in (("ASC", "DESC"), ("DESC", "ASC"), ("MC", "IC"), ("IC", "MC")):
        if a in recs and b not in recs:
            opp = (recs[a]["degree"] + 180.0) % 360.0
            recs[b] = {
                "sign": SIGNS[int(opp // 30) % 12],
                "degree_in_sign": round(opp % 30, 4),
                "degree": round(opp, 4),
            }
    return recs


def parse_houses(text: str) -> dict:
    """Куспиды: «1 дом: Скорпион 27°36′50″» — ровно 12 строк."""
    out, errors = {}, []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if _is_noise(line):
            continue
        m = re.match(r"^\s*(\d{1,2})\s*(?:дом)?\s*[:.\-]?\s+(\S+)\s+(.+)$", line)
        if not m:
            errors.append(f"строка {i}: ожидал «N дом: Знак Градус» — «{line}»")
            continue
        try:
            h = int(m.group(1))
            if not (1 <= h <= 12):
                raise ValueError("номер дома 1–12")
            sign = normalize_sign(m.group(2))
            deg_in = _parse_degree(m.group(3))
        except ValueError as e:
            errors.append(f"строка {i}: {e}")
            continue
        out[h] = {
            "sign": sign,
            "degree_in_sign": deg_in,
            "degree": sign_degree_to_absolute(sign, deg_in),
        }
    missing = [str(h) for h in range(1, 13) if h not in out]
    if missing:
        errors.append("не введены дома: " + ", ".join(missing))
    if errors:
        raise ValueError("\n".join(errors))
    return out


def parse_rulers(text: str) -> dict:
    """Управители: «1 дом: Солнце» или «1 Солнце». Опциональный блок."""
    out, errors = {}, []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if _is_noise(line):
            continue
        m = re.match(r"^\s*(\d{1,2})\s*(?:дом)?\s*[:.\-]?\s+(.+)$", line)
        if not m:
            errors.append(f"строка {i}: ожидал «N дом: Планета» — «{line}»")
            continue
        try:
            h = int(m.group(1))
            if not (1 <= h <= 12):
                raise ValueError("номер дома 1–12")
            ruler = _norm_point(m.group(2).split()[0])
        except (ValueError, IndexError) as e:
            errors.append(f"строка {i}: {e}")
            continue
        out[h] = ruler
    missing = [str(h) for h in range(1, 13) if h not in out]
    if missing:
        errors.append("не введены управители домов: " + ", ".join(missing))
    if errors:
        raise ValueError("\n".join(errors))
    return out


def parse_aspects(text: str) -> list:
    """Сгруппированный формат:
        Солнце:
        △ Нептун
        ⚹ Плутон
        Меркурий:
        — без мажорных аспектов
    Орбисы источник не даёт → пишем 0. Симметричные пары дедуплицируются."""
    out, errors = [], []
    seen = set()
    cur = None
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if _is_noise(line):
            continue
        low = line.lower()
        if line.startswith(("—", "–", "-")) or "без мажорных" in low or "нет аспект" in low:
            continue
        sym = line[0]
        if sym in ASPECT_SYMBOLS:
            if cur is None:
                errors.append(f"строка {i}: аспект «{line}» без точки-владельца")
                continue
            target_raw = line[1:].strip()
            try:
                p2 = _ASPECT_TARGETS.get(target_raw.lower())
                if p2 is None:
                    p2 = _ASPECT_TARGETS[target_raw.split()[0].lower()] \
                        if target_raw.split()[0].lower() in _ASPECT_TARGETS else None
                if p2 is None:
                    raise ValueError(f"неизвестная точка «{target_raw}»")
            except (ValueError, IndexError):
                errors.append(f"строка {i}: неизвестная точка «{target_raw}»")
                continue
            asp = ASPECT_SYMBOLS[sym]
            key = (frozenset((cur, p2)), asp)
            if cur != p2 and key not in seen:
                seen.add(key)
                out.append({"planet1": cur, "planet2": p2,
                            "aspect": asp, "orb": 0.0})
            continue
        # заголовок «Точка:»
        candidate = line.rstrip(":").strip()
        key = candidate.lower()
        if key in _ASPECT_TARGETS:
            cur = _ASPECT_TARGETS[key]
        # иначе — мусорная строка, игнор
    if errors:
        raise ValueError("\n".join(errors))
    return out


# ────────────── описание блоков ──────────────

BLOCK_TITLES = {
    "birth":    "1. Основные данные",
    "planets":  "2. Планеты",
    "axes":     "3. Оси карты",
    "houses":   "4. Дома (куспиды)",
    "rulers":   "5. Управители домов",
    "aspects":  "6. Аспекты",
    "elements": "7. Стихии и кресты",
}

BLOCK_TEMPLATES = {
    "birth": (
        "✍️ *1. Основные данные*\n\nВставь одним сообщением:\n"
        "`Дата рождения: 07.10.2003`\n`Время рождения: 12:15`\n"
        "`Город рождения: Москва`"
    ),
    "planets": (
        "✍️ *2. Планеты*\n\nВставь секции ПЛАНЕТЫ + ЛУННЫЕ УЗЛЫ + "
        "ДОП. ТОЧКИ как есть (с разделителями `━━━` — не мешают). Формат:\n"
        "`Солнце:`\n`Знак: Весы`\n`Дом: 11`\n`Градус: 13°39′12″`\n\n"
        "Нужны 10 планет; узлы/Лилит/Селена/Хирон — по желанию, "
        "будут учитываться в транзитах. «(R)» можно не убирать."
    ),
    "axes": (
        "✍️ *3. Оси карты*\n\nВставь блок ОСИ КАРТЫ:\n"
        "`Асцендент:`\n`Знак: Скорпион`\n`Градус: 27°36′50″`\n\n"
        "Достаточно Асцендента и MC — Десцендент и IC достроятся сами."
    ),
    "houses": (
        "✍️ *4. Куспиды домов*\n\nВставь блок КУСПИДЫ ДОМОВ, 12 строк:\n"
        "`1 дом: Скорпион 27°36′50″`\n`2 дом: Козерог 0°31′02″`\n`…`"
    ),
    "rulers": (
        "✍️ *5. Управители домов* (необязательный блок)\n\n12 строк:\n"
        "`1 дом: Плутон`\n`2 дом: Сатурн`\n`…`\n\n"
        "Если источник не даёт — пропусти этот блок."
    ),
    "aspects": (
        "✍️ *6. Аспекты*\n\nВставь блок ОСНОВНЫЕ АСПЕКТЫ как есть:\n"
        "`Солнце:`\n`△ Нептун`\n`⚹ Плутон`\n`□ Сатурн`\n\n"
        "Символы: ☌ соединение, ☍ оппозиция, △ трин, ⚹ секстиль, "
        "□ квадрат. «— без мажорных аспектов» — нормально, пропустится."
    ),
}

BLOCK_PARSERS = {
    "birth": ("birth", parse_birth),
    "planets": ("planets", parse_planets),
    "axes": ("axes", parse_axes),
    "houses": ("houses", parse_houses),
    "rulers": ("rulers", parse_rulers),
    "aspects": ("aspects", parse_aspects),
}


# ────────────────────────── меню ──────────────────────────

def _draft(context):
    return context.user_data.setdefault("draft", {})


def _filled(draft, key) -> bool:
    v = draft.get(key)
    return bool(v) if key != "aspects" else (key in draft)


def _core_planets(draft) -> dict:
    pl = draft.get("planets", {})
    return {k: v for k, v in pl.items() if k in CORE_PLANETS}


def _menu_markup(draft) -> InlineKeyboardMarkup:
    def mark(k):
        return "✅" if _filled(draft, k) else "⬜"
    rows = [
        [InlineKeyboardButton(f"{mark('birth')} 1. Основные данные", callback_data="nb:birth")],
        [InlineKeyboardButton(f"{mark('planets')} 2. Планеты", callback_data="nb:planets")],
        [InlineKeyboardButton(f"{mark('axes')} 3. Оси карты", callback_data="nb:axes")],
        [InlineKeyboardButton(f"{mark('houses')} 4. Дома", callback_data="nb:houses")],
        [InlineKeyboardButton(f"{mark('rulers')} 5. Управители домов", callback_data="nb:rulers")],
        [InlineKeyboardButton(f"{mark('aspects')} 6. Аспекты", callback_data="nb:aspects")],
        [InlineKeyboardButton("📊 7. Стихии и кресты (авто)", callback_data="nb:elements")],
        [
            InlineKeyboardButton("💾 Сохранить", callback_data="nb:save"),
            InlineKeyboardButton("❌ Отмена", callback_data="nb:cancel"),
        ],
    ]
    return InlineKeyboardMarkup(rows)


def _menu_text(draft) -> str:
    pl = draft.get("planets", {})
    n_core = len(_core_planets(draft))
    n_extra = len(pl) - n_core
    n_h = len(draft.get("houses", {}))
    n_r = len(draft.get("rulers", {}))
    n_ax = len(draft.get("axes", {}))
    n_as = len(draft.get("aspects", [])) if "aspects" in draft else 0
    return (
        "🌟 *Натальная карта — ручной ввод*\n\n"
        "Жми блок → бот даст шаблон → вставь данные одним сообщением.\n"
        "Заполнять можно в любом порядке. ✅ = блок заполнен.\n\n"
        f"В черновике: планет {n_core}/10 (+доп. точек {n_extra}), "
        f"домов {n_h}/12, управителей {n_r}/12, осей {n_ax}/4, "
        f"аспектов {n_as}.\n\nКогда хватит — «💾 Сохранить»."
    )


def _load_draft_from_db(context):
    draft = _draft(context)
    birth = get_birth_data()
    if any(birth.values()):
        draft["birth"] = birth
    pl = {}
    for planet, sign, degree, house in get_natal_chart():
        pl[planet] = {
            "sign": sign,
            "degree_in_sign": round(float(degree) % 30, 4),
            "degree": float(degree),
            "house": int(house),
        }
    if pl:
        draft["planets"] = pl
    ax = {}
    for axis, sign, degree in get_natal_axes():
        ax[axis] = {
            "sign": sign,
            "degree_in_sign": round(float(degree) % 30, 4),
            "degree": float(degree),
        }
    if ax:
        draft["axes"] = ax
    ho = {}
    for h, sign, degree in get_natal_houses():
        ho[int(h)] = {
            "sign": sign,
            "degree_in_sign": round(float(degree) % 30, 4),
            "degree": float(degree),
        }
    if ho:
        draft["houses"] = ho
    ru = {int(h): r for h, r in get_natal_rulers()}
    if ru:
        draft["rulers"] = ru
    asp = [
        {"planet1": p1, "planet2": p2, "aspect": a, "orb": o}
        for p1, p2, a, o in get_natal_aspects()
    ]
    if asp:
        draft["aspects"] = asp


async def setup_natal_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    _load_draft_from_db(context)
    draft = _draft(context)
    await update.message.reply_text(
        _menu_text(draft), parse_mode="Markdown",
        reply_markup=_menu_markup(draft),
    )
    return STATE_MENU


async def _show_menu(msg, context, prefix=""):
    draft = _draft(context)
    await msg.reply_text(
        (prefix + "\n\n" if prefix else "") + _menu_text(draft),
        parse_mode="Markdown", reply_markup=_menu_markup(draft),
    )
    return STATE_MENU


async def menu_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    action = query.data.split(":", 1)[1]
    draft = _draft(context)

    if action == "cancel":
        context.user_data.clear()
        await query.edit_message_text("❌ Ввод отменён. Ничего не сохранено.")
        return ConversationHandler.END

    if action == "save":
        return await _do_save(update, context)

    if action == "elements":
        core = _core_planets(draft)
        if not core:
            await query.message.reply_text(
                "📊 Стихии и кресты считаются из 10 планет — сначала "
                "заполни блок «2. Планеты».")
            return STATE_MENU
        dist = element_cross_distribution(core)
        el = "  ".join(f"{k}: {v}" for k, v in dist["elements"].items())
        cr = "  ".join(f"{k}: {v}" for k, v in dist["crosses"].items())
        await query.message.reply_text(
            f"📊 *Стихии и кресты* (авто из {len(core)} планет)\n\n"
            f"Стихии — {el}\nКресты — {cr}",
            parse_mode="Markdown",
        )
        return STATE_MENU

    if action in BLOCK_TEMPLATES:
        context.user_data["block"] = action
        kb = InlineKeyboardMarkup(
            [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="nb:back")]])
        await query.message.reply_text(
            BLOCK_TEMPLATES[action], parse_mode="Markdown", reply_markup=kb)
        return STATE_AWAIT_BLOCK

    return STATE_MENU


async def block_back(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("block", None)
    return await _show_menu(query.message, context)


async def block_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    block = context.user_data.get("block")
    if block not in BLOCK_PARSERS:
        return await _show_menu(update.message, context)
    key, parser = BLOCK_PARSERS[block]
    try:
        result = parser(update.message.text)
    except ValueError as e:
        await update.message.reply_text(
            f"⚠️ Не разобрал блок «{BLOCK_TITLES[block]}»:\n\n{e}\n\n"
            "Поправь и пришли блок ещё раз (или «⬅️ Назад в меню»).")
        return STATE_AWAIT_BLOCK
    _draft(context)[key] = result
    context.user_data.pop("block", None)
    return await _show_menu(
        update.message, context, prefix=f"✅ Блок «{BLOCK_TITLES[block]}» принят.")


async def _do_save(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    draft = _draft(context)
    saved = []
    if draft.get("birth"):
        save_birth_data(draft["birth"]); saved.append("основные данные")
    if draft.get("planets"):
        save_natal_chart(draft["planets"]); saved.append("планеты")
    if draft.get("axes"):
        save_natal_axes(draft["axes"]); saved.append("оси")
    if draft.get("houses"):
        save_natal_houses(draft["houses"]); saved.append("дома")
    if draft.get("rulers"):
        save_natal_rulers(draft["rulers"]); saved.append("управители")
    if "aspects" in draft:
        save_natal_aspects(draft["aspects"]); saved.append("аспекты")

    if not saved:
        await query.answer("Нечего сохранять — черновик пуст", show_alert=True)
        return STATE_MENU

    extra = ""
    core = _core_planets(draft)
    if core:
        dist = element_cross_distribution(core)
        el = " ".join(f"{k[:3]}.{v}" for k, v in dist["elements"].items())
        extra = f"\n\n📊 Стихии (авто, 10 планет): {el}"
    if draft.get("houses") and len(draft["houses"]) == 12:
        extra += "\n🪐 Куспиды есть → транзиты по домам появятся в «расскажи про день»."

    context.user_data.clear()
    await query.edit_message_text(
        "✅ Натальная карта сохранена.\nЗаписано: " + ", ".join(saved) + extra)
    return ConversationHandler.END


async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Операция отменена.")
    return ConversationHandler.END


def build_setup_natal_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("setup_natal", setup_natal_start)],
        states={
            STATE_MENU: [
                CallbackQueryHandler(block_back, pattern="^nb:back$"),
                CallbackQueryHandler(menu_click, pattern="^nb:"),
            ],
            STATE_AWAIT_BLOCK: [
                CallbackQueryHandler(block_back, pattern="^nb:back$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, block_input),
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_handler)],
        allow_reentry=True,
    )
