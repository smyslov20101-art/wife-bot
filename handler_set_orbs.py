import logging
from telegram import Update
from telegram.ext import ContextTypes, CommandHandler
from db import get_orbs, set_setting

logger = logging.getLogger(__name__)

VALID_ASPECTS = {"соединение", "оппозиция", "трин", "секстиль", "квадрат"}

async def set_orbs_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        current = get_orbs()
        lines = [f"• {k}: {v}°" for k, v in current.items()]
        await update.message.reply_text(
            "Текущие орбисы:\n" + "\n".join(lines) +
            "\n\nИспользование:\n/set_orbs соединение=8, оппозиция=8, трин=6, секстиль=4, квадрат=6"
        )
        return
    raw = " ".join(context.args)
    pairs = [p.strip() for p in raw.split(",") if p.strip()]
    parsed = {}
    errors = []
    for pair in pairs:
        if "=" not in pair:
            errors.append(f"Неверный формат «{pair}» (ожидается ключ=значение)")
            continue
        key, _, val = pair.partition("=")
        key = key.strip().lower()
        val = val.strip()
        if key not in VALID_ASPECTS:
            errors.append(f"Неизвестный аспект «{key}». Допустимые: {', '.join(VALID_ASPECTS)}")
            continue
        try:
            num = float(val.replace(",", "."))
            if num <= 0:
                raise ValueError
        except ValueError:
            errors.append(f"Неверное значение орба для «{key}»: «{val}» (должно быть число > 0)")
            continue
        parsed[key] = num
    if errors:
        await update.message.reply_text("Ошибки:\n" + "\n".join(f"• {e}" for e in errors))
        return
    for key, val in parsed.items():
        set_setting(f"orb_{key}", str(val))
    all_orbs = get_orbs()
    lines = [f"• {k}: {v}°" for k, v in all_orbs.items()]
    await update.message.reply_text(
        "✅ Орбисы обновлены!\n\nАктуальные значения:\n" + "\n".join(lines)
    )

def build_set_orbs_handler() -> CommandHandler:
    return CommandHandler("set_orbs", set_orbs_handler)
