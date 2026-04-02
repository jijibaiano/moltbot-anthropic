"""
Utility functions for the Polymarket Endgame Sweep Trading Bot.
"""

import re
import sys
from datetime import datetime
from loguru import logger

from config import VALID_QUESTION_KEYWORDS, LOG_PATH


def format_currency(amount: float) -> str:
    """Format a dollar amount with comma separators. Example: 1234.5 -> '$1,234.50'."""
    return f"${amount:,.2f}"


def format_percentage(value: float) -> str:
    """Format a decimal as a percentage string. Example: 0.0345 -> '3.45%'."""
    return f"{value * 100:.2f}%"


def format_time_remaining(target_datetime: datetime) -> str:
    """Return a human-readable string like '12d 3h' for time until target."""
    now = datetime.utcnow()
    delta = target_datetime - now
    if delta.total_seconds() <= 0:
        return "expired"
    days = delta.days
    hours = delta.seconds // 3600
    if days > 0:
        return f"{days}d {hours}h"
    minutes = (delta.seconds % 3600) // 60
    if hours > 0:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def calculate_net_profit(entry_price: float, shares: float, fee_pct: float = 0.02) -> float:
    """Calculate net profit assuming shares resolve to $1.00.

    profit = shares * (1.0 - entry_price) - fee
    fee = shares * 1.0 * fee_pct  (charged on winnings)
    """
    gross = shares * (1.0 - entry_price)
    fee = shares * 1.0 * fee_pct
    return gross - fee


def calculate_roi(cost: float, profit: float) -> float:
    """Return ROI as a decimal fraction. Example: 0.03 means 3%."""
    if cost <= 0:
        return 0.0
    return profit / cost


def is_valid_market_question(question: str) -> bool:
    """Check whether the market question contains expected binary-outcome keywords."""
    lower = question.lower()
    return any(kw in lower for kw in VALID_QUESTION_KEYWORDS)


def sanitize_market_name(name: str) -> str:
    """Truncate and clean a market name for display."""
    cleaned = re.sub(r"\s+", " ", name).strip()
    if len(cleaned) > 80:
        cleaned = cleaned[:77] + "..."
    return cleaned


def setup_logging() -> None:
    """Configure loguru to log to both stderr and a rotating log file."""
    logger.remove()  # Remove default handler

    # Console handler
    logger.add(
        sys.stderr,
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    )

    # File handler with rotation
    logger.add(
        LOG_PATH,
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function} - {message}",
        rotation="10 MB",
        retention="30 days",
        compression="gz",
    )
