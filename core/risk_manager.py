"""
Risk manager for the Polymarket Endgame Sweep Trading Bot.
Enforces hard limits before every trade and monitors open positions.
"""

from __future__ import annotations

import os
from pathlib import Path

from loguru import logger

from config import (
    MAX_OPEN_POSITIONS,
    MAX_TRADE_SIZE_PCT,
    DAILY_LOSS_KILL_PCT,
    WEEKLY_LOSS_KILL_PCT,
    EXIT_PROBABILITY_THRESHOLD,
    KILL_SWITCH_FLAG,
    STARTING_CAPITAL,
)
from database.db import get_open_trades, get_daily_pnl, get_weekly_pnl


def _kill_switch_path() -> Path:
    return Path(KILL_SWITCH_FLAG)


def is_kill_switch_active() -> bool:
    """Check whether the kill switch flag file exists."""
    return _kill_switch_path().exists()


def activate_kill_switch(reason: str) -> None:
    """Activate the kill switch by writing a flag file.

    This cannot be bypassed programmatically — the flag file must be
    manually deleted by an operator to resume trading.
    """
    path = _kill_switch_path()
    path.write_text(f"KILL SWITCH ACTIVATED\nReason: {reason}\n")
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        pass
    logger.critical(f"KILL SWITCH ACTIVATED: {reason}")


def can_trade(current_capital: float, trade_cost: float) -> tuple[bool, str]:
    """Run all pre-trade risk checks.

    Returns (allowed, reason). If allowed is False, the trade MUST NOT proceed.
    """
    # 1. Kill switch check
    if is_kill_switch_active():
        return False, "Kill switch is active — trading halted"

    # 2. Max open positions
    open_trades = get_open_trades()
    if len(open_trades) >= MAX_OPEN_POSITIONS:
        return False, f"Max open positions reached ({MAX_OPEN_POSITIONS})"

    # 3. Single trade size limit
    max_trade = current_capital * MAX_TRADE_SIZE_PCT
    if trade_cost > max_trade:
        return False, (
            f"Trade cost ${trade_cost:.2f} exceeds "
            f"{MAX_TRADE_SIZE_PCT*100:.0f}% of capital (${max_trade:.2f})"
        )

    # 4. Daily loss kill switch
    daily_pnl = get_daily_pnl()
    daily_pct = daily_pnl / STARTING_CAPITAL if STARTING_CAPITAL > 0 else 0
    if daily_pct <= DAILY_LOSS_KILL_PCT:
        activate_kill_switch(
            f"Daily loss limit reached: {daily_pct*100:.1f}%"
        )
        return False, f"Daily loss kill switch triggered ({daily_pct*100:.1f}%)"

    # 5. Weekly loss kill switch
    weekly_pnl = get_weekly_pnl()
    weekly_pct = weekly_pnl / STARTING_CAPITAL if STARTING_CAPITAL > 0 else 0
    if weekly_pct <= WEEKLY_LOSS_KILL_PCT:
        activate_kill_switch(
            f"Weekly loss limit reached: {weekly_pct*100:.1f}%"
        )
        return False, f"Weekly loss kill switch triggered ({weekly_pct*100:.1f}%)"

    return True, "All checks passed"


def check_positions_for_exit(current_prices: dict[str, float]) -> list[dict]:
    """Check open positions against current market prices.

    Args:
        current_prices: Mapping of token_id -> current probability.

    Returns:
        List of trades that should be exited (probability dropped below threshold).
    """
    open_trades = get_open_trades()
    to_exit: list[dict] = []

    for trade in open_trades:
        token_id = trade.get("token_id", "")
        current_price = current_prices.get(token_id)

        if current_price is None:
            continue

        if current_price < EXIT_PROBABILITY_THRESHOLD:
            logger.warning(
                f"EXIT SIGNAL: {trade['market_name'][:50]} | "
                f"current={current_price:.4f} < threshold={EXIT_PROBABILITY_THRESHOLD}"
            )
            to_exit.append({**trade, "current_price": current_price})

    return to_exit


def get_risk_status(current_capital: float) -> dict:
    """Return a summary of current risk metrics."""
    open_trades = get_open_trades()
    daily_pnl = get_daily_pnl()
    weekly_pnl = get_weekly_pnl()

    return {
        "kill_switch_active": is_kill_switch_active(),
        "open_positions": len(open_trades),
        "max_positions": MAX_OPEN_POSITIONS,
        "daily_pnl": daily_pnl,
        "daily_pnl_pct": daily_pnl / STARTING_CAPITAL if STARTING_CAPITAL > 0 else 0,
        "weekly_pnl": weekly_pnl,
        "weekly_pnl_pct": weekly_pnl / STARTING_CAPITAL if STARTING_CAPITAL > 0 else 0,
        "current_capital": current_capital,
        "max_trade_size": current_capital * MAX_TRADE_SIZE_PCT,
    }
