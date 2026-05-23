import logging
import os
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from db import init_db
from handler_setup_natal import build_setup_natal_handler
from handler_set_orbs import build_set_orbs_handler
from handler_cycle import build_cycle_handler, build_show_cycle_handler
from handler_day import build_day_handlers

load_dotenv()
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

HELP_TEXT = (
    "👋 Привет! Я твой личный женский бот.\n\n"
    "Что я умею сейчас:\n"
    "• /setup_natal — ввести натальную карту вручную (данные с sotis online)\n"
    "• /set_orbs — посмотреть/изменить орбисы аспектов\n"
    "• /start_cycle — задать дату месячных и длину цикла\n"
    "• /update_cycle — поправить дату цикла\n"
    "• /cycle — текущий день и фаза цикла\n"
    "• «расскажи про день» или /day — цикл + транзиты одним сообщением\n"
    "• /cancel — отменить текущий ввод\n\n"
    "Порядок: введи /setup_natal и /start_cycle, потом пиши «расскажи про день»."
)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(HELP_TEXT)

def main():
    init_db()
    token = os.getenv("BOT_TOKEN")
    if not token or token.startswith("сюда_"):
        raise RuntimeError("BOT_TOKEN не задан в .env (вставь токен от @BotFather)")
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(build_setup_natal_handler())
    app.add_handler(build_set_orbs_handler())
    app.add_handler(build_cycle_handler())
    app.add_handler(build_show_cycle_handler())
    for h in build_day_handlers():
        app.add_handler(h)
    logger.info("Бот запущен.")
    app.run_polling()

if __name__ == "__main__":
    main()
