import sqlite3
import os
from dotenv import load_dotenv

load_dotenv()
DB_PATH = os.getenv("DB_PATH", "astro_bot.db")

def get_connection():
    return sqlite3.connect(DB_PATH)

def init_db():
    conn = get_connection()
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS cycle_log (
            id INTEGER PRIMARY KEY,
            start_date DATE,
            cycle_length INTEGER DEFAULT 28
        );
        CREATE TABLE IF NOT EXISTS natal_chart (
            id INTEGER PRIMARY KEY,
            planet TEXT,
            sign TEXT,
            degree REAL,
            house INTEGER
        );
        CREATE TABLE IF NOT EXISTS natal_aspects (
            id INTEGER PRIMARY KEY,
            planet1 TEXT,
            planet2 TEXT,
            aspect TEXT,
            orb REAL
        );
        CREATE TABLE IF NOT EXISTS natal_axes (
            axis TEXT PRIMARY KEY,
            sign TEXT,
            degree REAL
        );
        CREATE TABLE IF NOT EXISTS natal_houses (
            house INTEGER PRIMARY KEY,
            sign TEXT,
            degree REAL
        );
        CREATE TABLE IF NOT EXISTS natal_rulers (
            house INTEGER PRIMARY KEY,
            ruler TEXT
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
    """)
    defaults = {
        "orb_соединение": "8",
        "orb_оппозиция": "8",
        "orb_трин": "6",
        "orb_секстиль": "4",
        "orb_квадрат": "6",
        "timezone": "UTC",
    }
    for key, value in defaults.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def get_setting(key: str) -> str | None:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row[0] if row else None

def set_setting(key: str, value: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))
    conn.commit()
    conn.close()

def get_orbs() -> dict:
    aspects = ["соединение", "оппозиция", "трин", "секстиль", "квадрат"]
    result = {}
    conn = get_connection()
    cur = conn.cursor()
    for asp in aspects:
        cur.execute("SELECT value FROM settings WHERE key = ?", (f"orb_{asp}",))
        row = cur.fetchone()
        result[asp] = float(row[0]) if row else 6.0
    conn.close()
    return result

def save_natal_chart(planets: dict):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM natal_chart")
    for planet_name, data in planets.items():
        cur.execute(
            "INSERT INTO natal_chart (planet, sign, degree, house) VALUES (?, ?, ?, ?)",
            (planet_name, data["sign"], data["degree"], data["house"])
        )
    conn.commit()
    conn.close()

def save_natal_aspects(aspects: list):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM natal_aspects")
    for asp in aspects:
        cur.execute(
            "INSERT INTO natal_aspects (planet1, planet2, aspect, orb) VALUES (?, ?, ?, ?)",
            (asp["planet1"], asp["planet2"], asp["aspect"], asp["orb"])
        )
    conn.commit()
    conn.close()

def save_cycle(start_date: str, cycle_length: int):
    """Сохраняет дату начала последних месячных (ISO YYYY-MM-DD) и длину цикла.
    Хранится одна запись — при повторном вводе старая перезаписывается."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM cycle_log")
    cur.execute(
        "INSERT INTO cycle_log (start_date, cycle_length) VALUES (?, ?)",
        (start_date, cycle_length)
    )
    conn.commit()
    conn.close()

def get_cycle() -> tuple | None:
    """Возвращает (start_date, cycle_length) или None, если цикл не задан."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT start_date, cycle_length FROM cycle_log ORDER BY id DESC LIMIT 1")
    row = cur.fetchone()
    conn.close()
    return row if row else None

def get_natal_chart() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT planet, sign, degree, house FROM natal_chart")
    rows = cur.fetchall()
    conn.close()
    return rows

def get_natal_aspects() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT planet1, planet2, aspect, orb FROM natal_aspects")
    rows = cur.fetchall()
    conn.close()
    return rows

# ── Блок 1: основные данные рождения (хранятся в settings как key/value) ──

def save_birth_data(birth: dict):
    """birth = {'date': '...', 'time': '...', 'city': '...'} — любые могут быть пустыми."""
    for k in ("date", "time", "city"):
        set_setting(f"birth_{k}", birth.get(k, "") or "")

def get_birth_data() -> dict:
    return {
        "date": get_setting("birth_date") or "",
        "time": get_setting("birth_time") or "",
        "city": get_setting("birth_city") or "",
    }

# ── Блок 3: оси карты (ASC/DESC/MC/IC), degree — абсолютный градус 0–360 ──

def save_natal_axes(axes: dict):
    """axes = {'ASC': {'sign':..,'degree':абс}, ...}"""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM natal_axes")
    for axis, d in axes.items():
        cur.execute(
            "INSERT INTO natal_axes (axis, sign, degree) VALUES (?, ?, ?)",
            (axis, d["sign"], d["degree"])
        )
    conn.commit()
    conn.close()

def get_natal_axes() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT axis, sign, degree FROM natal_axes")
    rows = cur.fetchall()
    conn.close()
    return rows

# ── Блок 4: куспиды 12 домов, degree — абсолютный градус начала дома ──

def save_natal_houses(houses: dict):
    """houses = {1: {'sign':..,'degree':абс}, ... 12: {...}}"""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM natal_houses")
    for h, d in houses.items():
        cur.execute(
            "INSERT INTO natal_houses (house, sign, degree) VALUES (?, ?, ?)",
            (int(h), d["sign"], d["degree"])
        )
    conn.commit()
    conn.close()

def get_natal_houses() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT house, sign, degree FROM natal_houses ORDER BY house")
    rows = cur.fetchall()
    conn.close()
    return rows

# ── Блок 5: управители домов ──

def save_natal_rulers(rulers: dict):
    """rulers = {1: 'Марс', 2: 'Венера', ...}"""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM natal_rulers")
    for h, ruler in rulers.items():
        cur.execute(
            "INSERT INTO natal_rulers (house, ruler) VALUES (?, ?)",
            (int(h), ruler)
        )
    conn.commit()
    conn.close()

def get_natal_rulers() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT house, ruler FROM natal_rulers ORDER BY house")
    rows = cur.fetchall()
    conn.close()
    return rows
