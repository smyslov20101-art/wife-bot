import logging
from telegram import Update
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, filters
)
from cycle import parse_date, compute_phase, format_cycle
from db import save_cycle, get_cycle

logger = logging.getLogger(__name__)

STATE_DATE, STATE_LENGTH = range(2)


async def start_cycle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text(
        "🩸 Настройка цикла.\n\n"
        "Введите дату начала последних месячных в формате ДД.ММ.ГГГГ:"
    )
    return STATE_DATE


async def cycle_date(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    try:
        d = parse_date(text)
    except (ValueError, TypeError):
        await update.message.reply_text(
            "Неверный формат. Введите дату как ДД.ММ.ГГГГ (например 05.05.2026):"
        )
        return STATE_DATE
    context.user_data["cycle_start"] = d.isoformat()
    await update.message.reply_text(
        "Введите среднюю длину цикла в днях (число 20–45).\n"
        "Если не знаете — отправьте `-`, возьму стандартные 28.",
        parse_mode="Markdown"
    )
    return STATE_LENGTH


async def cycle_length(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if text == "-":
        length = 28
    else:
        try:
            length = int(text)
            if not (20 <= length <= 45):
                raise ValueError
        except ValueError:
            await update.message.reply_text(
                "Введите целое число от 20 до 45, либо `-` для стандартных 28:",
                parse_mode="Markdown"
            )
            return STATE_LENGTH
    start_iso = context.user_data["cycle_start"]
    save_cycle(start_iso, length)
    context.user_data.clear()

    import datetime
    info = compute_phase(datetime.date.fromisoformat(start_iso), length)
    await update.message.reply_text(
        "✅ Цикл сохранён!\n\n" + format_cycle(info) +
        "\n\nКоманда «расскажи про день» соберёт это вместе с транзитами.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END


async def cancel_cycle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Настройка цикла отменена.")
    return ConversationHandler.END


async def show_cycle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Быстрый показ текущей фазы без диалога."""
    row = get_cycle()
    if not row:
        await update.message.reply_text(
            "Цикл ещё не задан. Введите его командой /start_cycle"
        )
        return
    import datetime
    start_iso, length = row
    info = compute_phase(datetime.date.fromisoformat(start_iso), int(length))
    await update.message.reply_text(format_cycle(info), parse_mode="Markdown")


def build_cycle_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[
            CommandHandler("start_cycle", start_cycle),
            CommandHandler("update_cycle", start_cycle),
        ],
        states={
            STATE_DATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, cycle_date)
            ],
            STATE_LENGTH: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, cycle_length)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel_cycle)],
        allow_reentry=True,
    )


def build_show_cycle_handler() -> CommandHandler:
    return CommandHandler("cycle", show_cycle)
