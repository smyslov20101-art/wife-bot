"""Логика женского цикла: по дате последних месячных и длине цикла
определяет текущий день и фазу + краткое описание состояния.

Модель: лютеиновая фаза почти постоянна (~14 дней), поэтому овуляция
привязана к (длина_цикла - 14), а не жёстко к 14-му дню — так корректно
для циклов не по 28 дней.
"""
import datetime

MENSTRUATION_DAYS = 5  # дней менструации в начале цикла

PHASE_INFO = {
    "Менструация": (
        "🩸",
        "Низкая энергия, тело отдыхает. Нормально хотеть покоя. "
        "Поддержи себя: тепло, сон, лёгкая еда, без перегрузок."
    ),
    "Фолликулярная": (
        "🌱",
        "Энергия растёт, настроение и ясность ума на подъёме. "
        "Хорошее время для новых дел, планирования, активности."
    ),
    "Овуляция": (
        "☀️",
        "Пик энергии и общительности, максимум сил. "
        "Лучшее время для важных встреч, переговоров, нагрузок."
    ),
    "Лютеиновая": (
        "🌙",
        "Энергия плавно снижается, возможна раздражительность и ПМС. "
        "Снижай темп, больше заботы о себе, меньше жёстких дедлайнов."
    ),
}


def parse_date(date_str: str) -> datetime.date:
    """ДД.ММ.ГГГГ → date. Бросает ValueError при неверном формате."""
    day, month, year = map(int, date_str.strip().split("."))
    return datetime.date(year, month, day)


def compute_phase(start_date: datetime.date, cycle_length: int,
                   today: datetime.date | None = None) -> dict:
    """Возвращает {day, cycle_length, phase, emoji, description}.

    day — номер дня в текущем цикле (1..cycle_length), считается по модулю,
    так что работает и спустя много месяцев без повторного ввода даты.
    """
    if today is None:
        today = datetime.date.today()
    delta = (today - start_date).days
    if delta < 0:
        delta = 0
    day = delta % cycle_length + 1

    ovulation_day = max(cycle_length - 14, MENSTRUATION_DAYS + 1)

    if day <= MENSTRUATION_DAYS:
        phase = "Менструация"
    elif day < ovulation_day - 1:
        phase = "Фолликулярная"
    elif day <= ovulation_day + 1:
        phase = "Овуляция"
    else:
        phase = "Лютеиновая"

    emoji, description = PHASE_INFO[phase]
    return {
        "day": day,
        "cycle_length": cycle_length,
        "phase": phase,
        "emoji": emoji,
        "description": description,
    }


def format_cycle(info: dict) -> str:
    """Человекочитаемый блок про цикл для сообщения боту."""
    return (
        f"{info['emoji']} *День цикла:* {info['day']} из {info['cycle_length']}\n"
        f"*Фаза:* {info['phase']}\n"
        f"{info['description']}"
    )
