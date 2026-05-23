"""Астрологическая математика без тяжёлых движков.

Натальная карта вводится вручную, поэтому здесь только чистые функции:
перевод знак+градус → абсолютный градус и поиск аспектов.
Транзиты (положение планет «сегодня») добавим в Фазе 3 через skyfield.
"""

SIGNS = [
    "Овен", "Телец", "Близнецы", "Рак",
    "Лев", "Дева", "Весы", "Скорпион",
    "Стрелец", "Козерог", "Водолей", "Рыбы"
]

ASPECT_ANGLES = {
    "соединение": 0,
    "оппозиция": 180,
    "трин": 120,
    "секстиль": 60,
    "квадрат": 90,
}

# Стихии и кресты однозначно следуют из знака — считаем сами.
ELEMENTS = {
    "Огонь": ["Овен", "Лев", "Стрелец"],
    "Земля": ["Телец", "Дева", "Козерог"],
    "Воздух": ["Близнецы", "Весы", "Водолей"],
    "Вода": ["Рак", "Скорпион", "Рыбы"],
}
CROSSES = {
    "Кардинальный": ["Овен", "Рак", "Весы", "Козерог"],
    "Фиксированный": ["Телец", "Лев", "Скорпион", "Водолей"],
    "Мутабельный": ["Близнецы", "Дева", "Стрелец", "Рыбы"],
}
_SIGN_ELEMENT = {sg: el for el, sgs in ELEMENTS.items() for sg in sgs}
_SIGN_CROSS = {sg: cr for cr, sgs in CROSSES.items() for sg in sgs}


def normalize_sign(sign: str) -> str:
    """Приводит знак к канонической форме («овен» → «Овен»). ValueError если не знак."""
    s = sign.strip()
    for canon in SIGNS:
        if canon.lower() == s.lower():
            return canon
    raise ValueError(f"Неизвестный знак: {sign}")


def sign_degree_to_absolute(sign: str, degree: float) -> float:
    """Знак (Овен) + градус внутри знака → абсолютный градус эклиптики 0–360."""
    canon = normalize_sign(sign)
    return round(SIGNS.index(canon) * 30.0 + degree, 4)


def element_cross_distribution(planets) -> dict:
    """Распределение по стихиям и крестам из знаков планет.

    planets — dict {имя: {'sign':..}} ИЛИ список (planet, sign, degree, house).
    Возвращает {'elements': {стихия: n}, 'crosses': {крест: n}}.
    """
    if isinstance(planets, dict):
        signs = [d["sign"] for d in planets.values()]
    else:
        signs = [row[1] for row in planets]
    el = {k: 0 for k in ELEMENTS}
    cr = {k: 0 for k in CROSSES}
    for s in signs:
        try:
            canon = normalize_sign(s)
        except ValueError:
            continue
        el[_SIGN_ELEMENT[canon]] += 1
        cr[_SIGN_CROSS[canon]] += 1
    return {"elements": el, "crosses": cr}


def house_of_degree(abs_deg: float, cusps: list) -> int | None:
    """В каком натальном доме лежит абсолютный градус.

    cusps — список (house:int, cusp_abs_degree:float), дома 1..12.
    Дом n идёт от своего куспида до куспида следующего дома (по кругу).
    """
    if not cusps or len(cusps) < 12:
        return None
    ordered = sorted(((int(h), float(d)) for h, d, *_ in cusps), key=lambda x: x[0])
    deg = abs_deg % 360.0
    for i in range(12):
        h, start = ordered[i]
        _, end = ordered[(i + 1) % 12]
        start %= 360.0
        end %= 360.0
        if start <= end:
            inside = start <= deg < end
        else:  # дом пересекает 0° Овна
            inside = deg >= start or deg < end
        if inside:
            return h
    return None


def transit_houses(transit_pos: dict, cusps: list) -> list:
    """Через какой натальный дом сейчас идёт каждая транзитная планета.

    Возвращает список {'transit': имя, 'house': n}, по порядку планет.
    Пусто, если куспиды не заданы (нет 12 домов).
    """
    if not cusps or len(cusps) < 12:
        return []
    out = []
    for name, deg in transit_pos.items():
        h = house_of_degree(deg, cusps)
        if h is not None:
            out.append({"transit": name, "house": h})
    return out

_TRANSIT_BODIES = [
    ("Солнце", "sun"),
    ("Луна", "moon"),
    ("Меркурий", "mercury"),
    ("Венера", "venus"),
    ("Марс", "mars"),
    ("Юпитер", "jupiter barycenter"),
    ("Сатурн", "saturn barycenter"),
    ("Уран", "uranus barycenter"),
    ("Нептун", "neptune barycenter"),
    ("Плутон", "pluto barycenter"),
]

_eph = None
_ts = None
_earth = None


def _load_ephemeris():
    """Лениво грузит skyfield и файл эфемерид (рядом с этим модулем)."""
    global _eph, _ts, _earth
    if _eph is not None:
        return
    import os
    from skyfield.api import Loader
    here = os.path.dirname(os.path.abspath(__file__))
    load = Loader(here)
    _eph = load("de421.bsp")
    _ts = load.timescale()
    _earth = _eph["earth"]


def get_transit_positions(when=None) -> dict:
    """Геоцентрическая эклиптическая долгота планет «сейчас» (или на момент
    `when` — datetime в UTC). {имя_планеты: абсолютный градус 0–360}."""
    _load_ephemeris()
    if when is None:
        t = _ts.now()
    else:
        t = _ts.from_datetime(when)
    result = {}
    for ru_name, body_key in _TRANSIT_BODIES:
        body = _eph[body_key]
        _, lon, _ = _earth.at(t).observe(body).apparent().ecliptic_latlon(epoch=t)
        result[ru_name] = round(lon.degrees % 360.0, 4)
    return result


def transit_aspects(natal: list, transit_pos: dict, orbs: dict) -> list:
    """Аспекты транзитных планет к натальным.

    natal — список (planet, sign, degree, house) из БД.
    Возвращает список {transit, natal, aspect, orb}, отсортированный по орбу.
    """
    found = []
    for t_name, t_deg in transit_pos.items():
        for n_planet, _sign, n_deg, _house in natal:
            diff = abs(t_deg - float(n_deg))
            if diff > 180:
                diff = 360 - diff
            for asp_name, asp_angle in ASPECT_ANGLES.items():
                orb_limit = orbs.get(asp_name, 6.0)
                actual_orb = abs(diff - asp_angle)
                if actual_orb <= orb_limit:
                    found.append({
                        "transit": t_name,
                        "natal": n_planet,
                        "aspect": asp_name,
                        "orb": round(actual_orb, 2),
                    })
                    break
    found.sort(key=lambda a: a["orb"])
    return found


def calculate_aspects(planets_dict: dict, orbs_dict: dict) -> list:
    """Ищет аспекты между планетами по абсолютным градусам и орбисам."""
    planets = [(name, data["degree"]) for name, data in planets_dict.items()]
    aspects_found = []
    for i in range(len(planets)):
        for j in range(i + 1, len(planets)):
            name1, deg1 = planets[i]
            name2, deg2 = planets[j]
            diff = abs(deg1 - deg2)
            if diff > 180:
                diff = 360 - diff
            for asp_name, asp_angle in ASPECT_ANGLES.items():
                orb_limit = orbs_dict.get(asp_name, 6.0)
                actual_orb = abs(diff - asp_angle)
                if actual_orb <= orb_limit:
                    aspects_found.append({
                        "planet1": name1,
                        "planet2": name2,
                        "aspect": asp_name,
                        "orb": round(actual_orb, 4),
                    })
                    break
    return aspects_found
