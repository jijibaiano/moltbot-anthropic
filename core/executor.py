"""
Order execution engine for the Polymarket Endgame Sweep Trading Bot.
Places FOK (Fill or Kill) limit orders via the Polymarket CLOB API.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Optional

from loguru import logger

from config import (
    POLYMARKET_PRIVATE_KEY,
    POLYMARKET_API_KEY,
    POLYMARKET_API_SECRET,
    POLYMARKET_API_PASSPHRASE,
    CLOB_API_URL,
    DRY_RUN,
    MAX_RETRY_ATTEMPTS,
)
from core.analyzer import AnalysisResult
from database.db import log_trade


@dataclass
class ExecutionResult:
    """Outcome of an order execution attempt."""
    success: bool
    trade_id: Optional[int] = None
    order_id: Optional[str] = None
    shares: float = 0.0
    cost: float = 0.0
    error: Optional[str] = None


def _get_clob_client():
    """Create and return a CLOB API client.

    Returns None if credentials are missing.
    """
    if not POLYMARKET_PRIVATE_KEY:
        logger.warning("POLYMARKET_PRIVATE_KEY not set; cannot create CLOB client")
        return None

    try:
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import ApiCreds

        creds = ApiCreds(
            api_key=POLYMARKET_API_KEY,
            api_secret=POLYMARKET_API_SECRET,
            api_passphrase=POLYMARKET_API_PASSPHRASE,
        )
        client = ClobClient(
            CLOB_API_URL,
            key=POLYMARKET_PRIVATE_KEY,
            chain_id=137,  # Polygon mainnet
            creds=creds,
        )
        return client
    except Exception as exc:
        logger.error(f"Failed to create CLOB client: {exc}")
        return None


def _place_order(client, token_id: str, price: float, size: float) -> dict:
    """Place a FOK limit order to buy YES tokens.

    Returns the order response dict or raises an exception.
    """
    from py_clob_client.order_builder.constants import BUY

    order_args = {
        "token_id": token_id,
        "price": round(price, 4),
        "size": round(size, 2),
        "side": BUY,
    }

    # Build and sign the order
    signed_order = client.create_order(order_args)
    # Post the order with FOK time-in-force
    response = client.post_order(signed_order, order_type="FOK")
    return response


async def execute_trade(
    analysis: AnalysisResult,
    trade_size_usd: float,
) -> ExecutionResult:
    """Execute a trade for the given analysis result.

    Parameters
    ----------
    analysis : AnalysisResult
        The analyzed opportunity to trade.
    trade_size_usd : float
        Dollar amount to spend on this trade.

    Returns
    -------
    ExecutionResult
        Outcome of the execution.
    """
    opp = analysis.opportunity
    entry_price = opp.probability
    shares = trade_size_usd / entry_price
    cost = trade_size_usd

    logger.info(
        f"{'[DRY RUN] ' if DRY_RUN else ''}Executing trade: "
        f"{opp.question[:50]} | price={entry_price:.4f} | "
        f"shares={shares:.2f} | cost=${cost:.2f}"
    )

    # --- DRY RUN ---
    if DRY_RUN:
        trade_id = log_trade(
            market_id=opp.market_id,
            market_name=opp.question,
            token_id=opp.token_id,
            entry_price=entry_price,
            shares=shares,
            cost=cost,
        )
        logger.info(f"[DRY RUN] Trade logged with id={trade_id}")
        return ExecutionResult(
            success=True,
            trade_id=trade_id,
            order_id="dry_run",
            shares=shares,
            cost=cost,
        )

    # --- LIVE EXECUTION ---
    client = _get_clob_client()
    if client is None:
        return ExecutionResult(success=False, error="CLOB client unavailable")

    last_error: Optional[str] = None
    for attempt in range(1, MAX_RETRY_ATTEMPTS + 1):
        try:
            logger.info(f"Order attempt {attempt}/{MAX_RETRY_ATTEMPTS}")
            response = await asyncio.to_thread(
                _place_order, client, opp.token_id, entry_price, shares
            )

            order_id = response.get("orderID") or response.get("id", "unknown")
            logger.info(f"Order placed successfully: {order_id}")

            trade_id = log_trade(
                market_id=opp.market_id,
                market_name=opp.question,
                token_id=opp.token_id,
                entry_price=entry_price,
                shares=shares,
                cost=cost,
            )

            return ExecutionResult(
                success=True,
                trade_id=trade_id,
                order_id=str(order_id),
                shares=shares,
                cost=cost,
            )

        except Exception as exc:
            last_error = str(exc)
            logger.warning(f"Order attempt {attempt} failed: {last_error}")
            if attempt < MAX_RETRY_ATTEMPTS:
                await asyncio.sleep(2 ** attempt)  # Exponential backoff

    logger.error(f"All {MAX_RETRY_ATTEMPTS} order attempts failed for {opp.question[:50]}")
    return ExecutionResult(success=False, error=last_error)
