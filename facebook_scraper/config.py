"""Configuration centralisée pour le scraper Facebook."""

import os
from dotenv import load_dotenv

load_dotenv()

# --- MongoDB ---
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.getenv("MONGO_DB", "facebook_scraper")

# --- Proxy ---
DEFAULT_PROXY = os.getenv("PROXY_URL")  # http://user:pass@host:port

# --- Browser ---
HEADLESS = os.getenv("HEADLESS", "true").lower() == "true"
DEFAULT_VIEWPORT = {"width": 1366, "height": 768}
DEFAULT_LOCALE = "fr-FR"
DEFAULT_TIMEZONE = "Europe/Paris"
USER_DATA_DIR = os.getenv("USER_DATA_DIR", "/tmp/fb_scraper_sessions")

# --- Scraping ---
MIN_DELAY = float(os.getenv("MIN_DELAY", "1.5"))
MAX_DELAY = float(os.getenv("MAX_DELAY", "4.0"))
DEFAULT_LIMIT = int(os.getenv("DEFAULT_LIMIT", "50"))
MAX_COMMENT_DEPTH = int(os.getenv("MAX_COMMENT_DEPTH", "3"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

# --- Cookies ---
COOKIES_FILE = os.getenv("COOKIES_FILE", "cookies.json")

# --- Logging ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
