import logging
import datetime
from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, MessageHandler, filters

from db import get_cycle, get_natal_chart, get_orbs, get_natal_houses
from cycle import compute_phase, format_cycle
from astro import get_transit_positions, transit_aspects, transit_houses

logger = logging.getLogger(__name__)


def _cycle_block() -> str:
    row = get_cycle()
    if not row:
        return "🩸 *Цикл:* не задан. Введите его командой /start_cycle"
    start_iso, length = row
    info = compute_phase(datetime.date.fromisoformat(start_iso), int(length))
    return format_cycle(info)


def _transit_block(positions: dict) -> str:
    natal = get_natal_chart()
    if not natal:
        return "🪐 *Транзиты:* натальная карта не введена. Команда /setup_natal"
    aspects = transit_aspects(natal, positions, get_orbs())
    if not aspects:
        return "🪐 *Транзиты:* сегодня значимых аспектов к натальной карте нет."
    lines = ["🪐 *Активные транзиты сегодня:*"]
    for a in aspects:
        lines.append(
            f"• {a['transit']} {a['aspect']} натальн. {a['natal']} (орб {a['orb']}°)"
        )
    return "\n".join(lines)


def _houses_block(positions: dict) -> str:
    """Через какой натальный дом сейчас идёт каждая транзитная планета.
    Работает, только если введены куспиды 12 домов (блок «4. Дома»)."""
    cusps = get_natal_houses()
    if not cusps or len(cusps) < 12:
        return ("🏠 *Транзиты по домам:* нужны куспиды 12 домов — "
                "заполни блок «4. Дома» в /setup_natal.")
    placements = transit_houses(positions, cusps)
    if not placements:
        return ""
    lines = ["🏠 *Транзитные планеты по натальным домам:*"]
    for p in placements:
        lines.append(f"• {p['transit']} → натальный {p['house']} дом")
    return "\n".join(lines)


async def tell_day(update: Update, context: ContextTypes.DEFAULT_TYPE):
    today = datetime.date.today().strftime("%d.%m.%Y")
    parts = [f"📅 *{today}*", _cycle_block()]
    if not get_natal_chart():
        parts.append("🪐 *Транзиты:* натальная карта не введена. Команда /setup_natal")
    else:
        try:
            positions = get_transit_positions()
            parts.append(_transit_block(positions))
            houses = _houses_block(positions)
            if houses:
                parts.append(houses)
        except Exception as e:
            logger.error(f"transit calc error: {e}")
            parts.append(f"🪐 *Транзиты:* не удалось рассчитать ({e})")
    await update.message.reply_text("\n\n".join(parts), parse_mode="Markdown")


def build_day_handlers() -> list:
    """Триггеры: команда /day и фраза «расскажи про день» в любом регистре."""
    pattern = filters.Regex(r"(?i)\bрасскажи\s+про\s+день\b")
    return [
        CommandHandler("day", tell_day),
        MessageHandler(filters.TEXT & ~filters.COMMAND & pattern, tell_day),
    ]
