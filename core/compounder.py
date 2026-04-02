"""
Auto-compounding logic for the Polymarket Endgame Sweep Trading Bot.
Recalculates trade sizes after wins and tracks compound growth.
"""

from __future__ import annotations

from loguru import logger

from config import MAX_TRADE_SIZE_PCT, TRADE_SIZE_ROUND_DOWN, STARTING_CAPITAL
from database.db import snapshot_capital, get_trade_stats


class Compounder:
    """Manages trade sizing and compound growth tracking."""

    def __init__(self, current_capital: float | None = None):
        self._capital = current_capital or STARTING_CAPITAL

    @property
    def capital(self) -> float:
        return self._capital

    @capital.setter
    def capital(self, value: float) -> None:
        self._capital = value

    def get_trade_size(self) -> float:
        """Calculate the next trade size.

        Base size = MAX_TRADE_SIZE_PCT of current capital, rounded down
        to the nearest TRADE_SIZE_ROUND_DOWN dollars.
        """
        raw = self._capital * MAX_TRADE_SIZE_PCT
        size = int(raw / TRADE_SIZE_ROUND_DOWN) * TRADE_SIZE_ROUND_DOWN
        return max(float(size), 0.0)

    def record_win(self, profit: float) -> float:
        """Record a winning trade and update capital.

        Returns the new trade size.
        """
        self._capital += profit
        new_size = self.get_trade_size()
        logger.info(
            f"WIN recorded: +${profit:.2f} | "
            f"Capital: ${self._capital:.2f} | "
            f"Next trade size: ${new_size:.2f}"
        )
        snapshot_capital(self._capital)
        return new_size

    def record_loss(self, loss: float) -> float:
        """Record a losing trade and update capital.

        Args:
            loss: Positive number representing the loss amount.

        Returns the new trade size.
        """
        self._capital -= abs(loss)
        new_size = self.get_trade_size()
        logger.info(
            f"LOSS recorded: -${abs(loss):.2f} | "
            f"Capital: ${self._capital:.2f} | "
            f"Next trade size: ${new_size:.2f}"
        )
        snapshot_capital(self._capital)
        return new_size

    def take_snapshot(self) -> None:
        """Take a capital snapshot for growth tracking."""
        snapshot_capital(self._capital)

    def get_growth_pct(self) -> float:
        """Return total growth percentage since starting capital."""
        if STARTING_CAPITAL <= 0:
            return 0.0
        return (self._capital - STARTING_CAPITAL) / STARTING_CAPITAL

    def get_summary(self) -> dict:
        """Return a summary of compound growth metrics."""
        stats = get_trade_stats()
        return {
            "starting_capital": STARTING_CAPITAL,
            "current_capital": self._capital,
            "growth_pct": self.get_growth_pct(),
            "next_trade_size": self.get_trade_size(),
            "total_profit": stats["total_profit"],
            "wins": stats["wins"],
            "losses": stats["losses"],
            "win_rate": stats["win_rate"],
        }
