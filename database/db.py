"""
SQLite trade logger for Polymarket Endgame Sweep Trading Bot.
Stores trades, capital snapshots, and scan logs.
"""

import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from config import DB_PATH


def _connect() -> sqlite3.Connection:
    """Return a connection with row_factory set to sqlite3.Row."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    """Create all tables if they do not exist, then set DB file permissions."""
    conn = _connect()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT,
                market_name TEXT,
                token_id TEXT,
                entry_price REAL,
                shares REAL,
                cost REAL,
                status TEXT DEFAULT 'open',
                profit REAL DEFAULT 0,
                exit_price REAL,
                opened_at TEXT,
                closed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS capital_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                amount REAL
            );

            CREATE TABLE IF NOT EXISTS scan_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                opportunities_found INTEGER,
                trades_executed INTEGER
            );
        """)
        conn.commit()
    finally:
        conn.close()

    # Set file permissions to 600 (owner read/write only)
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass


def log_trade(
    market_id: str,
    market_name: str,
    token_id: str,
    entry_price: float,
    shares: float,
    cost: float,
) -> int:
    """Insert a new open trade and return its row id."""
    conn = _connect()
    try:
        cur = conn.execute(
            """INSERT INTO trades
               (market_id, market_name, token_id, entry_price, shares, cost, status, opened_at)
               VALUES (?, ?, ?, ?, ?, ?, 'open', ?)""",
            (market_id, market_name, token_id, entry_price, shares, cost,
             datetime.utcnow().isoformat()),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def update_trade(
    trade_id: int,
    status: str,
    profit: float = 0.0,
    exit_price: Optional[float] = None,
) -> None:
    """Update an existing trade with status, profit, exit_price."""
    conn = _connect()
    try:
        conn.execute(
            """UPDATE trades
               SET status = ?, profit = ?, exit_price = ?, closed_at = ?
               WHERE id = ?""",
            (status, profit, exit_price, datetime.utcnow().isoformat(), trade_id),
        )
        conn.commit()
    finally:
        conn.close()


def get_open_trades() -> list[dict]:
    """Return all trades with status 'open'."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM trades WHERE status = 'open' ORDER BY opened_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_recent_trades(limit: int = 10) -> list[dict]:
    """Return the most recent trades (any status)."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def log_scan(opportunities_found: int, trades_executed: int) -> None:
    """Log a scan event."""
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO scan_logs (timestamp, opportunities_found, trades_executed) VALUES (?, ?, ?)",
            (datetime.utcnow().isoformat(), opportunities_found, trades_executed),
        )
        conn.commit()
    finally:
        conn.close()


def snapshot_capital(amount: float) -> None:
    """Record a daily capital snapshot."""
    conn = _connect()
    try:
        today = datetime.utcnow().strftime("%Y-%m-%d")
        # Upsert: replace if same date exists
        conn.execute(
            "DELETE FROM capital_snapshots WHERE date = ?", (today,)
        )
        conn.execute(
            "INSERT INTO capital_snapshots (date, amount) VALUES (?, ?)",
            (today, amount),
        )
        conn.commit()
    finally:
        conn.close()


def get_capital_history(days: int = 30) -> list[dict]:
    """Return capital snapshots for the last N days."""
    conn = _connect()
    try:
        cutoff = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")
        rows = conn.execute(
            "SELECT * FROM capital_snapshots WHERE date >= ? ORDER BY date ASC",
            (cutoff,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_trade_stats() -> dict:
    """Return aggregate trade statistics."""
    conn = _connect()
    try:
        total = conn.execute("SELECT COUNT(*) as c FROM trades").fetchone()["c"]
        wins = conn.execute(
            "SELECT COUNT(*) as c FROM trades WHERE status = 'won'"
        ).fetchone()["c"]
        losses = conn.execute(
            "SELECT COUNT(*) as c FROM trades WHERE status = 'lost'"
        ).fetchone()["c"]
        open_count = conn.execute(
            "SELECT COUNT(*) as c FROM trades WHERE status = 'open'"
        ).fetchone()["c"]
        total_profit = conn.execute(
            "SELECT COALESCE(SUM(profit), 0) as s FROM trades WHERE status IN ('won', 'lost')"
        ).fetchone()["s"]
        return {
            "total": total,
            "wins": wins,
            "losses": losses,
            "open": open_count,
            "total_profit": total_profit,
            "win_rate": (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0,
        }
    finally:
        conn.close()


def get_daily_pnl() -> float:
    """Return today's realized PnL."""
    conn = _connect()
    try:
        today = datetime.utcnow().strftime("%Y-%m-%d")
        row = conn.execute(
            "SELECT COALESCE(SUM(profit), 0) as s FROM trades WHERE closed_at LIKE ? AND status IN ('won', 'lost')",
            (f"{today}%",),
        ).fetchone()
        return row["s"]
    finally:
        conn.close()


def get_weekly_pnl() -> float:
    """Return this week's realized PnL."""
    conn = _connect()
    try:
        week_ago = (datetime.utcnow() - timedelta(days=7)).isoformat()
        row = conn.execute(
            "SELECT COALESCE(SUM(profit), 0) as s FROM trades WHERE closed_at >= ? AND status IN ('won', 'lost')",
            (week_ago,),
        ).fetchone()
        return row["s"]
    finally:
        conn.close()
