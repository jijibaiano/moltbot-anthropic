"""
Market scanner for the Polymarket Endgame Sweep Trading Bot.
Discovers high-probability YES markets via the Gamma API.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

import aiohttp
from loguru import logger

from config import (
    GAMMA_API_URL,
    MIN_PROBABILITY,
    MAX_PROBABILITY,
    MIN_LIQUIDITY,
    MIN_HOURS_TO_RESOLUTION,
)
from database.db import get_open_trades
from utils.helpers import is_valid_market_question, sanitize_market_name


@dataclass
class Opportunity:
    """A market opportunity discovered by the scanner."""
    market_id: str
    token_id: str
    question: str
    probability: float
    liquidity: float
    volume: float
    end_date: Optional[datetime]
    outcome: str  # "Yes" or "No"


async def _fetch_markets(session: aiohttp.ClientSession, offset: int = 0, limit: int = 100) -> list[dict]:
    """Fetch a page of active markets from the Gamma API."""
    params = {
        "active": "true",
        "closed": "false",
        "limit": str(limit),
        "offset": str(offset),
    }
    try:
        async with session.get(f"{GAMMA_API_URL}/markets", params=params, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            if resp.status == 200:
                return await resp.json()
            logger.warning(f"Gamma API returned status {resp.status}")
            return []
    except asyncio.TimeoutError:
        logger.warning("Gamma API request timed out")
        return []
    except Exception as exc:
        logger.error(f"Gamma API request failed: {exc}")
        return []


def _parse_end_date(raw: Optional[str]) -> Optional[datetime]:
    """Safely parse an ISO-format end date string."""
    if not raw:
        return None
    try:
        # Handle various ISO formats
        cleaned = raw.replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _extract_opportunities(markets: list[dict]) -> list[Opportunity]:
    """Extract qualifying opportunities from raw market data."""
    opportunities: list[Opportunity] = []
    now = datetime.utcnow()
    min_end = now + timedelta(hours=MIN_HOURS_TO_RESOLUTION)

    for market in markets:
        try:
            question = market.get("question", "")
            if not is_valid_market_question(question):
                continue

            end_date = _parse_end_date(market.get("endDate") or market.get("end_date_iso"))
            if end_date and end_date < min_end:
                continue

            # Process CLOB token outcomes
            clob_token_ids = market.get("clobTokenIds")
            outcomes_raw = market.get("outcomes")
            outcome_prices = market.get("outcomePrices")

            if not clob_token_ids or not outcomes_raw or not outcome_prices:
                continue

            # Parse JSON strings if needed
            if isinstance(outcomes_raw, str):
                import json
                outcomes_raw = json.loads(outcomes_raw)
            if isinstance(outcome_prices, str):
                import json
                outcome_prices = json.loads(outcome_prices)
            if isinstance(clob_token_ids, str):
                import json
                clob_token_ids = json.loads(clob_token_ids)

            liquidity = float(market.get("liquidity", 0) or 0)
            volume = float(market.get("volume", 0) or 0)
            market_id = market.get("id", "")

            for idx, outcome_label in enumerate(outcomes_raw):
                if idx >= len(outcome_prices) or idx >= len(clob_token_ids):
                    break

                price = float(outcome_prices[idx])
                token_id = clob_token_ids[idx]

                if MIN_PROBABILITY <= price <= MAX_PROBABILITY and liquidity >= MIN_LIQUIDITY:
                    opportunities.append(
                        Opportunity(
                            market_id=market_id,
                            token_id=token_id,
                            question=sanitize_market_name(question),
                            probability=price,
                            liquidity=liquidity,
                            volume=volume,
                            end_date=end_date,
                            outcome=str(outcome_label),
                        )
                    )
        except Exception as exc:
            logger.debug(f"Skipping market due to parse error: {exc}")
            continue

    return opportunities


async def scan_markets() -> list[Opportunity]:
    """Scan Polymarket for endgame sweep opportunities.

    Returns a list of Opportunity objects sorted by probability descending.
    Markets that already have an open position are excluded.
    """
    logger.info("Starting market scan...")

    # Gather existing open position market IDs so we don't duplicate
    open_trades = get_open_trades()
    open_market_ids = {t["market_id"] for t in open_trades}

    all_opportunities: list[Opportunity] = []

    async with aiohttp.ClientSession() as session:
        offset = 0
        page_size = 100
        max_pages = 10  # Safety limit

        for page in range(max_pages):
            markets = await _fetch_markets(session, offset=offset, limit=page_size)
            if not markets:
                break

            opps = _extract_opportunities(markets)
            all_opportunities.extend(opps)

            # If we got fewer than page_size, we've exhausted results
            if len(markets) < page_size:
                break

            offset += page_size

            # Rate limiting: small delay between pages
            await asyncio.sleep(0.5)

    # Filter out markets we already hold
    filtered = [o for o in all_opportunities if o.market_id not in open_market_ids]

    # Sort by probability descending (highest first)
    filtered.sort(key=lambda o: o.probability, reverse=True)

    logger.info(f"Scan complete: {len(filtered)} opportunities found (scanned {offset + len(all_opportunities)} markets)")
    return filtered
