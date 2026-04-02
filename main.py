"""
Polymarket Endgame Sweep Trading Bot
Automatically buys YES shares priced 95-99% and holds to resolution at $1.00.

Default mode: DRY_RUN=true (no real money until manually switched off).
"""

from __future__ import annotations

import asyncio
import signal
import sys
import threading
import time
from datetime import datetime

import uvicorn
from loguru import logger

from config import (
    POLYMARKET_API_KEY,
    POLYMARKET_API_SECRET,
    POLYMARKET_API_PASSPHRASE,
    POLYMARKET_PRIVATE_KEY,
    TELEGRAM_BOT_TOKEN,
    STARTING_CAPITAL,
    DRY_RUN,
    SCAN_INTERVAL_SECONDS,
    DASHBOARD_PORT,
)
from core.analyzer import analyze_all
from core.compounder import Compounder
from core.executor import execute_trade
from core.risk_manager import can_trade, is_kill_switch_active, check_positions_for_exit
from core.scanner import scan_markets
from dashboard.server import app as dashboard_app, set_bot_state
from database.db import init_db, log_scan, update_trade, get_trade_stats, snapshot_capital
from notifications.telegram import (
    send_scan_summary,
    send_trade_opened,
    send_trade_closed_loss,
    send_kill_switch,
)
from utils.helpers import setup_logging, format_currency


# ──────────────────────────────────────────────
# Global state
# ──────────────────────────────────────────────
_shutdown = asyncio.Event()
_compounder: Compounder | None = None


def _validate_env() -> None:
    """Validate required environment variables on startup."""
    missing: list[str] = []

    if not DRY_RUN:
        if not POLYMARKET_PRIVATE_KEY:
            missing.append("POLYMARKET_PRIVATE_KEY")
        if not POLYMARKET_API_KEY:
            missing.append("POLYMARKET_API_KEY")
        if not POLYMARKET_API_SECRET:
            missing.append("POLYMARKET_API_SECRET")
        if not POLYMARKET_API_PASSPHRASE:
            missing.append("POLYMARKET_API_PASSPHRASE")

    if missing:
        logger.error(f"Missing required env vars for LIVE mode: {', '.join(missing)}")
        sys.exit(1)

    if STARTING_CAPITAL <= 0:
        logger.error("STARTING_CAPITAL must be > 0")
        sys.exit(1)

    # Mask sensitive values in log
    logger.info("Environment validated OK")
    if TELEGRAM_BOT_TOKEN:
        logger.info("Telegram notifications: ENABLED")
    else:
        logger.info("Telegram notifications: DISABLED (no token)")


def _start_dashboard() -> None:
    """Run the FastAPI dashboard in a background thread."""
    config = uvicorn.Config(
        dashboard_app,
        host="0.0.0.0",
        port=DASHBOARD_PORT,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="dashboard")
    thread.start()
    logger.info(f"Dashboard started on http://0.0.0.0:{DASHBOARD_PORT}")


async def _scan_and_trade(compounder: Compounder) -> int:
    """Run one scan-analyze-execute cycle. Returns number of trades executed."""
    if is_kill_switch_active():
        logger.warning("Kill switch active — skipping scan cycle")
        return 0

    # 1. Scan
    opportunities = await scan_markets()

    # 2. Analyze
    accepted = analyze_all(opportunities)

    trades_executed = 0

    # 3. Execute approved trades
    for result in accepted:
        trade_size = compounder.get_trade_size()
        if trade_size <= 0:
            logger.warning("Trade size is $0 — insufficient capital")
            break

        # 4. Risk check
        allowed, reason = can_trade(compounder.capital, trade_size)
        if not allowed:
            logger.warning(f"Risk manager blocked trade: {reason}")
            if is_kill_switch_active():
                await send_kill_switch(reason, compounder.capital)
            break

        # 5. Execute
        exec_result = await execute_trade(result, trade_size)
        if exec_result.success:
            trades_executed += 1

            opp = result.opportunity
            days_to_res = 0.0
            if opp.end_date:
                days_to_res = max(
                    (opp.end_date - datetime.utcnow()).total_seconds() / 86400, 0
                )

            target = exec_result.shares * 1.0
            expected_profit = target - exec_result.cost - (exec_result.shares * 0.02)

            await send_trade_opened(
                market_name=opp.question,
                probability=opp.probability,
                shares=exec_result.shares,
                cost=exec_result.cost,
                target=target,
                expected_profit=expected_profit,
                resolution_days=days_to_res,
            )
        else:
            logger.error(f"Trade execution failed: {exec_result.error}")

    # Log scan
    log_scan(
        opportunities_found=len(opportunities),
        trades_executed=trades_executed,
    )

    return trades_executed


async def _monitor_positions(compounder: Compounder) -> None:
    """Check open positions for exit conditions.

    In DRY_RUN mode this is a no-op since we can't query live prices.
    """
    if DRY_RUN:
        return

    # In live mode we would fetch current prices for each open position token
    # and pass them to check_positions_for_exit. For now we log a check.
    from database.db import get_open_trades
    open_trades = get_open_trades()
    if not open_trades:
        return

    # Fetch current prices from Gamma API
    try:
        import aiohttp
        from config import GAMMA_API_URL

        current_prices: dict[str, float] = {}
        async with aiohttp.ClientSession() as session:
            for trade in open_trades:
                market_id = trade.get("market_id", "")
                try:
                    async with session.get(
                        f"{GAMMA_API_URL}/markets/{market_id}",
                        timeout=aiohttp.ClientTimeout(total=10),
                    ) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            # Parse outcome prices
                            import json
                            prices_raw = data.get("outcomePrices", "[]")
                            if isinstance(prices_raw, str):
                                prices_raw = json.loads(prices_raw)
                            token_ids = data.get("clobTokenIds", "[]")
                            if isinstance(token_ids, str):
                                token_ids = json.loads(token_ids)
                            for idx, tid in enumerate(token_ids):
                                if idx < len(prices_raw):
                                    current_prices[tid] = float(prices_raw[idx])
                except Exception as exc:
                    logger.debug(f"Failed to fetch price for {market_id}: {exc}")

        to_exit = check_positions_for_exit(current_prices)
        for trade_info in to_exit:
            current_price = trade_info["current_price"]
            loss = trade_info["cost"] - (trade_info["shares"] * current_price)
            update_trade(trade_info["id"], status="lost", profit=-abs(loss), exit_price=current_price)
            compounder.record_loss(abs(loss))
            await send_trade_closed_loss(
                market_name=trade_info["market_name"],
                loss=abs(loss),
                reason=f"Probability dropped to {current_price*100:.1f}%",
                capital=compounder.capital,
                kill_switch_active=is_kill_switch_active(),
            )
    except Exception as exc:
        logger.error(f"Position monitoring error: {exc}")


async def _hourly_summary(compounder: Compounder) -> None:
    """Send an hourly Telegram summary."""
    from database.db import get_open_trades
    open_trades = get_open_trades()

    await send_scan_summary(
        opportunities_count=0,
        best_opportunity="N/A",
        best_price=0.0,
        capital=compounder.capital,
        open_positions=len(open_trades),
    )


async def _main_loop() -> None:
    """Core bot loop: scan → analyze → risk check → execute → monitor."""
    global _compounder
    _compounder = Compounder(STARTING_CAPITAL)

    # Share state with dashboard
    set_bot_state({"current_capital": _compounder.capital})

    # Initial capital snapshot
    snapshot_capital(_compounder.capital)

    scan_count = 0
    last_hourly = 0.0

    logger.info(
        f"Bot started | Mode: {'DRY RUN' if DRY_RUN else 'LIVE'} | "
        f"Capital: {format_currency(STARTING_CAPITAL)} | "
        f"Scan interval: {SCAN_INTERVAL_SECONDS}s"
    )

    while not _shutdown.is_set():
        try:
            # Scan and trade
            trades = await _scan_and_trade(_compounder)
            scan_count += 1

            # Update dashboard state
            set_bot_state({"current_capital": _compounder.capital})

            # Monitor open positions every cycle
            await _monitor_positions(_compounder)

            # Hourly summary
            now = time.time()
            if now - last_hourly >= 3600:
                await _hourly_summary(_compounder)
                last_hourly = now

            # Daily capital snapshot
            _compounder.take_snapshot()

        except Exception as exc:
            logger.error(f"Main loop error: {exc}")

        # Wait for next scan interval or shutdown
        try:
            await asyncio.wait_for(
                _shutdown.wait(), timeout=SCAN_INTERVAL_SECONDS
            )
            break  # Shutdown requested
        except asyncio.TimeoutError:
            pass  # Normal timeout, continue scanning


def _handle_signal(signum: int, _frame) -> None:
    """Handle SIGINT/SIGTERM for graceful shutdown."""
    sig_name = signal.Signals(signum).name
    logger.info(f"Received {sig_name} — shutting down gracefully...")
    _shutdown.set()


def main() -> None:
    """Entry point."""
    # Setup logging
    setup_logging()

    logger.info("=" * 60)
    logger.info("  Polymarket Endgame Sweep Trading Bot")
    logger.info(f"  Mode: {'DRY RUN' if DRY_RUN else 'LIVE'}")
    logger.info("=" * 60)

    # Validate environment
    _validate_env()

    # Initialize database
    init_db()
    logger.info("Database initialized")

    # Register signal handlers
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    # Start dashboard
    _start_dashboard()

    # Run main loop
    try:
        asyncio.run(_main_loop())
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    finally:
        logger.info("Bot stopped")


if __name__ == "__main__":
    main()
