"""
Configuration module for Polymarket Endgame Sweep Trading Bot.
All settings loaded from environment variables with sensible defaults.
"""

import os
from dotenv import load_dotenv

load_dotenv()


def _get_float(key: str, default: float) -> float:
    return float(os.getenv(key, str(default)))


def _get_int(key: str, default: int) -> int:
    return int(os.getenv(key, str(default)))


def _get_bool(key: str, default: bool) -> bool:
    val = os.getenv(key, str(default)).lower()
    return val in ("true", "1", "yes")


# --------------- Polymarket API ---------------
POLYMARKET_PRIVATE_KEY = os.getenv("POLYMARKET_PRIVATE_KEY", "")
POLYMARKET_API_KEY = os.getenv("POLYMARKET_API_KEY", "")
POLYMARKET_API_SECRET = os.getenv("POLYMARKET_API_SECRET", "")
POLYMARKET_API_PASSPHRASE = os.getenv("POLYMARKET_API_PASSPHRASE", "")

CLOB_API_URL = "https://clob.polymarket.com"
GAMMA_API_URL = "https://gamma-api.polymarket.com"

# --------------- Telegram ---------------
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# --------------- Trading Parameters ---------------
STARTING_CAPITAL = _get_float("STARTING_CAPITAL", 500.0)
MAX_TRADE_SIZE_PCT = _get_float("MAX_TRADE_SIZE_PCT", 0.20)
MIN_PROBABILITY = _get_float("MIN_PROBABILITY", 0.95)
MAX_PROBABILITY = _get_float("MAX_PROBABILITY", 0.99)
MIN_NET_PROFIT_PCT = 0.015  # Reject trades with < 1.5% net profit after fees
FEE_PCT = 0.02  # 2% Polymarket fee
MIN_LIQUIDITY = 20.0  # Minimum $20 liquidity
MIN_HOURS_TO_RESOLUTION = 24  # At least 24h until resolution
TRADE_SIZE_ROUND_DOWN = 5  # Round trade size down to nearest $5

# --------------- Risk Limits ---------------
MAX_OPEN_POSITIONS = 3
DAILY_LOSS_KILL_PCT = -0.10  # -10% daily loss triggers kill switch
WEEKLY_LOSS_KILL_PCT = -0.20  # -20% weekly loss triggers kill switch
EXIT_PROBABILITY_THRESHOLD = 0.90  # Auto-exit if probability drops below this
MAX_RISK_SCORE = 7  # Reject opportunities with risk score > 7
MAX_RETRY_ATTEMPTS = 3  # Order retry attempts

# --------------- Operational ---------------
DRY_RUN = _get_bool("DRY_RUN", True)
SCAN_INTERVAL_SECONDS = _get_int("SCAN_INTERVAL_SECONDS", 60)
DASHBOARD_PORT = _get_int("DASHBOARD_PORT", 8080)

# --------------- File Paths ---------------
DB_PATH = "trades.db"
LOG_PATH = "bot.log"
KILL_SWITCH_FLAG = "kill_switch.flag"

# --------------- Valid Market Keywords ---------------
VALID_QUESTION_KEYWORDS = ["will", "does", "is", "wins", "reaches"]
