import os
from pathlib import Path
from dotenv import load_dotenv

# Base Directory
BASE_DIR = Path(__file__).resolve().parent

# Load .env file
load_dotenv(BASE_DIR / ".env")

# Telegram Configuration
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")

# CUS Torino Credentials
CUS_USERNAME = os.getenv("CUS_USERNAME", "")
CUS_PASSWORD = os.getenv("CUS_PASSWORD", "")

# Settings
HEADLESS = os.getenv("HEADLESS", "True").lower() in ("true", "1", "yes")
SCREENSHOTS_DIR = BASE_DIR / "screenshots"
SCREENSHOTS_DIR.mkdir(exist_ok=True)

# Jobs persistence file
JOBS_FILE = BASE_DIR / "jobs.json"

# Days of week mapping (Italian)
DAYS_IT = {
    0: "Lunedì",
    1: "Martedì",
    2: "Mercoledì",
    3: "Giovedì",
    4: "Venerdì",
    5: "Sabato",
    6: "Domenica"
}

DAYS_LOOKUP = {
    "lunedi": 0, "lunedì": 0, "lun": 0, "mon": 0, "monday": 0,
    "martedi": 1, "martedì": 1, "mar": 1, "tue": 1, "tuesday": 1,
    "mercoledi": 2, "mercoledì": 2, "mer": 2, "wed": 2, "wednesday": 2,
    "giovedi": 3, "giovedì": 3, "gio": 3, "thu": 3, "thursday": 3,
    "venerdi": 4, "venerdì": 4, "ven": 4, "fri": 4, "friday": 4,
    "sabato": 5, "sab": 5, "sat": 5, "saturday": 5,
    "domenica": 6, "dom": 6, "sun": 6, "sunday": 6
}
