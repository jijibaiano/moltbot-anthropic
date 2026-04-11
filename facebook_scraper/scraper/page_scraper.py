"""Scraper de pages Facebook publiques — 3 stratégies en cascade.

Ordre de priorité (style Apify) :
1. GraphQL interception — données JSON structurées
2. Embedded data extraction — JSON dans les <script>
3. mbasic.facebook.com — HTML simple
4. DOM parsing desktop — fallback ultime
"""

import re
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from scraper.browser import BrowserManager
from scraper.graphql_interceptor import GraphQLInterceptor
from scraper.data_extractor import EmbeddedDataExtractor
from scraper.mbasic_scraper import MbasicScraper
from scraper.post_scraper import PostScraper
from utils.helpers import (
    random_delay,
    human_scroll,
    simulate_mouse_movement,
    safe_get_text,
    safe_get_attribute,
    now_iso,
    parse_engagement_number,
    detect_captcha,
)
from config import MAX_RETRIES

logger = structlog.get_logger(__name__)


class PageScraper:
    """Scrape les pages Facebook avec cascade de stratégies."""

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager
        self._post_scraper = PostScraper(browser_manager)
        self._mbasic = MbasicScraper(browser_manager)

    @retry(
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def scrape_page(self, url: str, post_limit: int = 50) -> dict:
        """Scrape une page Facebook publique avec cascade de stratégies."""

        logger.info("page_scraper.start", url=url, limit=post_limit)

        # --- Stratégie 1+2 : GraphQL + embedded ---
        result = await self._strategy_graphql(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info("page_scraper.strategy_used", strategy="graphql+embedded", posts=len(result["posts"]))
            return result

        # --- Stratégie 3 : mbasic ---
        result = await self._strategy_mbasic(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info("page_scraper.strategy_used", strategy="mbasic", posts=len(result["posts"]))
            return result

        # --- Stratégie 4 : DOM desktop ---
        result = await self._strategy_dom(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info("page_scraper.strategy_used", strategy="dom", posts=len(result["posts"]))
            return result

        logger.warning("page_scraper.all_strategies_failed", url=url)
        return self._empty_page(url, error="all_strategies_failed")

    async def _strategy_graphql(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 1+2 : GraphQL interception + embedded data."""
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            interceptor = GraphQLInterceptor()
            await interceptor.attach(page)

            if not url.endswith("/"):
                url += "/"

            success = await self._browser.navigate(page, url)
            if not success:
                return None

            content = await page.content()
            if detect_captcha(content):
                logger.warning("page_scraper.captcha", url=url)
                return None

            await random_delay()
            await self._dismiss_popups(page)

            # Extraire les données embarquées
            extractor = EmbeddedDataExtractor()
            for payload in extractor.extract_from_html(content):
                interceptor._extract_from_response(payload)

            # Scroller pour charger plus de posts via GraphQL
            scroll_count = 0
            max_scrolls = min(post_limit, 50)
            while len(interceptor.get_posts()) < post_limit and scroll_count < max_scrolls:
                await human_scroll(page, scrolls=2)
                await random_delay(1.0, 2.5)
                scroll_count += 1
                if len(interceptor.get_posts()) >= post_limit:
                    break

            posts_data = interceptor.get_posts()
            page_info = interceptor.get_page_info()

            if not posts_data:
                return None

            page_name = page_info.get("name", "")
            if not page_name:
                page_name = await self._extract_name_from_dom(page)

            posts = self._format_posts(posts_data[:post_limit], page_name)

            return {
                "source": "facebook",
                "type": "page",
                "url": url,
                "content": page_name,
                "author": {"name": page_name, "profile_url": url},
                "engagement": {
                    "likes": page_info.get("likes", 0),
                    "comments": 0,
                    "shares": 0,
                },
                "metadata": {
                    "page_name": page_name,
                    "description": page_info.get("description", ""),
                    "category": page_info.get("category", ""),
                    "website": page_info.get("website", ""),
                    "email": page_info.get("email", ""),
                    "followers": page_info.get("followers", 0),
                    "likes": page_info.get("likes", 0),
                    "strategy": "graphql+embedded",
                },
                "scraped_at": now_iso(),
                "raw": {"graphql_responses": len(interceptor.get_raw_responses())},
                "posts": posts,
            }

        except Exception as e:
            logger.debug("page_scraper.graphql_failed", url=url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    async def _strategy_mbasic(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 3 : mbasic.facebook.com."""
        try:
            result = await self._mbasic.scrape_page_info(url, limit=post_limit)
            if result.get("error"):
                return None

            posts = result.get("posts", [])
            if not posts:
                return None

            page_info = result.get("page_info", {})
            page_name = page_info.get("name", "")

            return {
                "source": "facebook",
                "type": "page",
                "url": url,
                "content": page_name,
                "author": {"name": page_name, "profile_url": url},
                "engagement": {"likes": 0, "comments": 0, "shares": 0},
                "metadata": {
                    "page_name": page_name,
                    "strategy": "mbasic",
                },
                "scraped_at": now_iso(),
                "raw": {"strategy": "mbasic"},
                "posts": posts,
            }

        except Exception as e:
            logger.debug("page_scraper.mbasic_failed", url=url, error=str(e))
            return None

    async def _strategy_dom(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 4 : DOM parsing desktop."""
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            if not url.endswith("/"):
                url += "/"

            success = await self._browser.navigate(page, url)
            if not success:
                return None

            content = await page.content()
            if detect_captcha(content):
                return None

            await random_delay()
            await self._dismiss_popups(page)

            page_name = await self._extract_name_from_dom(page)
            page_metadata = await self._extract_metadata_from_dom(page)

            posts = await self._post_scraper.scrape_posts_from_feed(
                page, post_limit, page_name=page_name
            )

            if not posts:
                return None

            return {
                "source": "facebook",
                "type": "page",
                "url": url,
                "content": page_name,
                "author": {"name": page_name, "profile_url": url},
                "engagement": {
                    "likes": page_metadata.get("likes", 0),
                    "comments": 0,
                    "shares": 0,
                },
                "metadata": {
                    **page_metadata,
                    "page_name": page_name,
                    "strategy": "dom",
                },
                "scraped_at": now_iso(),
                "raw": {"strategy": "dom"},
                "posts": posts,
            }

        except Exception as e:
            logger.debug("page_scraper.dom_failed", url=url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    # --- Helpers ---

    def _format_posts(self, raw_posts: list[dict], page_name: str) -> list[dict]:
        formatted = []
        for p in raw_posts:
            formatted.append({
                "source": "facebook",
                "type": "post",
                "url": p.get("post_url", ""),
                "content": p.get("content", ""),
                "author": {
                    "name": p.get("author_name", ""),
                    "profile_url": p.get("author_url", ""),
                },
                "engagement": {
                    "likes": p.get("likes", 0),
                    "comments": p.get("comments", 0),
                    "shares": p.get("shares", 0),
                },
                "metadata": {
                    "page_name": page_name,
                    "group_name": "",
                    "timestamp": p.get("timestamp", ""),
                    "image_url": p.get("image_url", ""),
                    "strategy": "graphql",
                },
                "scraped_at": now_iso(),
                "raw": {"content_length": len(p.get("content", ""))},
            })
        return formatted

    async def _extract_name_from_dom(self, page) -> str:
        for sel in ["h1", "[role='main'] h1"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        return name
            except Exception:
                continue
        return ""

    async def _extract_metadata_from_dom(self, page) -> dict:
        metadata = {}
        try:
            body_text = await page.inner_text("body")
            for pattern in [r"([\d\s,.]+[KkMm]?)\s*(?:personnes?\s+aiment|likes?)"]:
                m = re.search(pattern, body_text, re.IGNORECASE)
                if m:
                    metadata["likes"] = parse_engagement_number(m.group(1))
                    break
            for pattern in [r"([\d\s,.]+[KkMm]?)\s*(?:abonn[eé]s?|followers?)"]:
                m = re.search(pattern, body_text, re.IGNORECASE)
                if m:
                    metadata["followers"] = parse_engagement_number(m.group(1))
                    break
        except Exception:
            pass
        return metadata

    async def _dismiss_popups(self, page) -> None:
        for sel in [
            "[data-testid='cookie-policy-manage-dialog-accept-button']",
            "div[role='dialog'] div[aria-label='Fermer']",
            "div[role='dialog'] div[aria-label='Close']",
            "button[data-cookiebanner='accept_button']",
            "div[role='dialog'] button:has-text('Pas maintenant')",
            "div[role='dialog'] button:has-text('Not now')",
        ]:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible():
                    await btn.click()
                    await random_delay(0.3, 0.8)
            except Exception:
                continue

    def _empty_page(self, url: str, error: str = "") -> dict:
        return {
            "source": "facebook",
            "type": "page",
            "url": url,
            "content": "",
            "author": {"name": "", "profile_url": url},
            "engagement": {"likes": 0, "comments": 0, "shares": 0},
            "metadata": {"page_name": "", "error": error},
            "scraped_at": now_iso(),
            "raw": {"error": error},
            "posts": [],
        }
