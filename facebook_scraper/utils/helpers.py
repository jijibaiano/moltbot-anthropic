"""Utilitaires communs : délais, scroll progressif, simulation souris, logging."""

import asyncio
import random
import structlog
from datetime import datetime, timezone

from config import MIN_DELAY, MAX_DELAY

logger = structlog.get_logger(__name__)


async def random_delay(min_s: float = MIN_DELAY, max_s: float = MAX_DELAY) -> None:
    """Pause aléatoire entre min_s et max_s secondes."""
    delay = random.uniform(min_s, max_s)
    await asyncio.sleep(delay)


async def human_scroll(page, scrolls: int = 3, direction: str = "down") -> None:
    """Scroll progressif simulant un comportement humain."""
    for _ in range(scrolls):
        delta = random.randint(300, 700)
        if direction == "up":
            delta = -delta
        await page.mouse.wheel(0, delta)
        await random_delay(0.5, 1.5)


async def simulate_mouse_movement(page) -> None:
    """Mouvements souris aléatoires pour paraître humain."""
    width = page.viewport_size["width"] if page.viewport_size else 1366
    height = page.viewport_size["height"] if page.viewport_size else 768
    for _ in range(random.randint(2, 5)):
        x = random.randint(100, width - 100)
        y = random.randint(100, height - 100)
        await page.mouse.move(x, y, steps=random.randint(5, 15))
        await random_delay(0.2, 0.6)


async def scroll_to_bottom(page, max_scrolls: int = 50, pause: float = 2.0) -> int:
    """Scroll jusqu'en bas de la page, retourne le nombre de scrolls effectués.
    S'arrête si la hauteur ne change plus après un scroll."""
    previous_height = await page.evaluate("document.body.scrollHeight")
    scroll_count = 0

    for _ in range(max_scrolls):
        await human_scroll(page, scrolls=1)
        await asyncio.sleep(pause + random.uniform(0, 1))
        scroll_count += 1

        current_height = await page.evaluate("document.body.scrollHeight")
        if current_height == previous_height:
            break
        previous_height = current_height

    return scroll_count


async def safe_get_text(element, default: str = "") -> str:
    """Extraction de texte sécurisée depuis un élément Playwright."""
    try:
        text = await element.inner_text()
        return text.strip() if text else default
    except Exception:
        return default


async def safe_get_attribute(element, attr: str, default: str = "") -> str:
    """Extraction d'attribut sécurisée depuis un élément Playwright."""
    try:
        value = await element.get_attribute(attr)
        return value.strip() if value else default
    except Exception:
        return default


def now_iso() -> str:
    """Timestamp ISO 8601 UTC courant."""
    return datetime.now(timezone.utc).isoformat()


def parse_engagement_number(text: str) -> int:
    """Parse les nombres d'engagement Facebook (ex: '1,2K', '3,4M', '125')."""
    if not text:
        return 0
    text = text.strip().upper().replace("\u00a0", "").replace(" ", "")
    text = text.replace(",", ".")
    try:
        if "M" in text:
            return int(float(text.replace("M", "")) * 1_000_000)
        if "K" in text:
            return int(float(text.replace("K", "")) * 1_000)
        # Supprimer les séparateurs de milliers restants
        text = text.replace(".", "")
        return int(text)
    except (ValueError, TypeError):
        return 0


def detect_captcha(page_content: str) -> bool:
    """Détecte si Facebook affiche un captcha ou checkpoint."""
    indicators = [
        "checkpoint",
        "captcha",
        "security check",
        "vérification de sécurité",
        "confirm your identity",
        "confirmez votre identité",
        "/checkpoint/",
    ]
    content_lower = page_content.lower()
    return any(indicator in content_lower for indicator in indicators)


def setup_logging(log_level: str = "INFO") -> None:
    """Configure le logging structuré JSON."""
    import logging

    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
