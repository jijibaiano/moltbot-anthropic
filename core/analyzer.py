"""
Opportunity analyzer for the Polymarket Endgame Sweep Trading Bot.
Evaluates each scanned opportunity for profitability and risk.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from loguru import logger

from config import FEE_PCT, MIN_NET_PROFIT_PCT, MAX_RISK_SCORE
from utils.helpers import calculate_net_profit, calculate_roi
from core.scanner import Opportunity


@dataclass
class AnalysisResult:
    """Full analysis of a market opportunity."""
    opportunity: Opportunity
    net_profit_per_share: float
    expected_roi: float
    risk_score: float  # 0-10
    days_to_resolution: float
    acceptable: bool
    rejection_reason: str = ""


def _calculate_risk_score(opportunity: Opportunity) -> float:
    """Calculate a risk score from 0 (safest) to 10 (riskiest).

    Factors:
      - Days until resolution: fewer days = lower risk
      - Market volume: higher volume = lower risk
      - Price stability proxy: higher probability = lower risk (closer to resolved)
    """
    score = 0.0

    # Days to resolution component (0-4 points)
    if opportunity.end_date:
        days = (opportunity.end_date - datetime.utcnow()).total_seconds() / 86400
        if days > 90:
            score += 4.0
        elif days > 30:
            score += 3.0
        elif days > 14:
            score += 2.0
        elif days > 7:
            score += 1.0
        # <= 7 days: 0 points (very safe for endgame)
    else:
        score += 3.0  # Unknown end date is moderately risky

    # Volume component (0-3 points) — low volume is risky
    vol = opportunity.volume
    if vol < 1_000:
        score += 3.0
    elif vol < 10_000:
        score += 2.0
    elif vol < 50_000:
        score += 1.0
    # >= 50k: 0 points

    # Liquidity component (0-2 points)
    liq = opportunity.liquidity
    if liq < 50:
        score += 2.0
    elif liq < 200:
        score += 1.0

    # Probability component (0-1 point)
    # Lower probability in our 0.95-0.99 range is slightly riskier
    if opportunity.probability < 0.96:
        score += 1.0

    return min(score, 10.0)


def _days_until(dt: datetime | None) -> float:
    """Return days until a target datetime, or -1 if unknown."""
    if dt is None:
        return -1.0
    delta = dt - datetime.utcnow()
    return max(delta.total_seconds() / 86400, 0.0)


def analyze_opportunity(opportunity: Opportunity) -> AnalysisResult:
    """Analyze a single opportunity and decide whether it's acceptable.

    Returns an AnalysisResult with the acceptance decision and all metrics.
    """
    entry_price = opportunity.probability
    # Assume 1 share for per-share metrics
    net_profit = calculate_net_profit(entry_price, shares=1.0, fee_pct=FEE_PCT)
    cost = entry_price * 1.0
    roi = calculate_roi(cost, net_profit)

    risk_score = _calculate_risk_score(opportunity)
    days = _days_until(opportunity.end_date)

    # Decision
    acceptable = True
    rejection_reason = ""

    if roi < MIN_NET_PROFIT_PCT:
        acceptable = False
        rejection_reason = f"ROI {roi:.4f} below minimum {MIN_NET_PROFIT_PCT}"
    elif risk_score > MAX_RISK_SCORE:
        acceptable = False
        rejection_reason = f"Risk score {risk_score:.1f} exceeds max {MAX_RISK_SCORE}"
    elif net_profit <= 0:
        acceptable = False
        rejection_reason = "Negative net profit after fees"

    result = AnalysisResult(
        opportunity=opportunity,
        net_profit_per_share=net_profit,
        expected_roi=roi,
        risk_score=risk_score,
        days_to_resolution=days,
        acceptable=acceptable,
        rejection_reason=rejection_reason,
    )

    if acceptable:
        logger.info(
            f"ACCEPTED: {opportunity.question[:50]} | "
            f"price={entry_price:.4f} roi={roi:.4f} risk={risk_score:.1f}"
        )
    else:
        logger.debug(
            f"REJECTED: {opportunity.question[:50]} | reason={rejection_reason}"
        )

    return result


def analyze_all(opportunities: list[Opportunity]) -> list[AnalysisResult]:
    """Analyze a list of opportunities and return only acceptable ones, sorted by ROI."""
    results = [analyze_opportunity(opp) for opp in opportunities]
    accepted = [r for r in results if r.acceptable]
    accepted.sort(key=lambda r: r.expected_roi, reverse=True)
    logger.info(f"Analysis complete: {len(accepted)}/{len(results)} opportunities accepted")
    return accepted
