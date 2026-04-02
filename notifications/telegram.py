"""
Telegram notification module for the Polymarket Endgame Sweep Trading Bot.
Sends formatted alerts for trades, scans, and emergencies.
"""

from __future__ import annotations

import asyncio

from loguru import logger

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


async def send_message(text: str) -> bool:
    """Send a Telegram message. Returns True on success."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.debug("Telegram not configured, skipping notification")
        return False

    try:
        import aiohttp

        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status == 200:
                    return True
                body = await resp.text()
                logger.warning(f"Telegram API returned {resp.status}: {body}")
                return False
    except Exception as exc:
        logger.error(f"Telegram send failed: {exc}")
        return False


async def send_scan_summary(
    opportunities_count: int,
    best_opportunity: str,
    best_price: float,
    capital: float,
    open_positions: int,
) -> bool:
    """Send hourly scan summary."""
    text = (
        f"\U0001f4ca <b>Scan Complete</b>\n"
        f"Opportunities: {opportunities_count}\n"
        f"Best: <i>{best_opportunity}</i> @ {best_price*100:.1f}%\n"
        f"Capital: ${capital:,.2f} | Open: {open_positions} positions"
    )
    return await send_message(text)


async def send_trade_opened(
    market_name: str,
    probability: float,
    shares: float,
    cost: float,
    target: float,
    expected_profit: float,
    resolution_days: float,
) -> bool:
    """Send trade opened alert."""
    roi_pct = (expected_profit / cost * 100) if cost > 0 else 0
    text = (
        f"\u2705 <b>TRADE OPENED</b>\n"
        f"Market: <i>{market_name}</i>\n"
        f"Probability: {probability*100:.1f}%\n"
        f"Bought: {shares:.0f} shares @ ${probability:.3f}\n"
        f"Cost: ${cost:.2f}\n"
        f"Target: ${target:.2f}\n"
        f"Expected profit: ${expected_profit:.2f} ({roi_pct:.2f}%)\n"
        f"Resolution: in {resolution_days:.0f} days"
    )
    return await send_message(text)


async def send_trade_closed_win(
    market_name: str,
    profit: float,
    capital: float,
    capital_change_pct: float,
    wins: int,
    losses: int,
    monthly_roi: float,
) -> bool:
    """Send winning trade closed alert."""
    text = (
        f"\U0001f4b0 <b>PROFIT LOCKED</b>\n"
        f"Market: <i>{market_name}</i>\n"
        f"Profit: +${profit:.2f} net\n"
        f"Capital: ${capital:,.2f} ({capital_change_pct:+.2f}%)\n"
        f"Session: {wins} wins / {losses} losses\n"
        f"Monthly ROI: {monthly_roi:+.2f}%"
    )
    return await send_message(text)


async def send_trade_closed_loss(
    market_name: str,
    loss: float,
    reason: str,
    capital: float,
    kill_switch_active: bool,
) -> bool:
    """Send losing trade closed alert."""
    ks_status = "TRIGGERED" if kill_switch_active else "NOT triggered"
    text = (
        f"\u26a0\ufe0f <b>POSITION EXITED</b>\n"
        f"Market: <i>{market_name}</i>\n"
        f"Loss: -${abs(loss):.2f}\n"
        f"Reason: {reason}\n"
        f"Capital: ${capital:,.2f}\n"
        f"Kill switch: {ks_status}"
    )
    return await send_message(text)


async def send_kill_switch(reason: str, capital: float) -> bool:
    """Send kill switch emergency alert."""
    text = (
        f"\U0001f6a8 <b>KILL SWITCH ACTIVATED</b>\n"
        f"{reason}\n"
        f"All trading STOPPED\n"
        f"Capital protected: ${capital:,.2f}\n"
        f"Manual review required"
    )
    return await send_message(text)
