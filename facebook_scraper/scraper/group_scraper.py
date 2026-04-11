"""Scraper de groupes Facebook publics — 3 stratégies en cascade.

Ordre de priorité (style Apify) :
1. GraphQL interception — données JSON structurées depuis /api/graphql/
2. Embedded data extraction — JSON dans les balises <script> du HTML
3. mbasic.facebook.com — HTML simple, sélecteurs stables
4. DOM parsing desktop — fallback ultime sur le DOM standard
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
    now_iso,
    parse_engagement_number,
    detect_captcha,
)
from config import MAX_RETRIES

logger = structlog.get_logger(__name__)


class GroupScraper:
    """Scrape les groupes Facebook avec cascade de stratégies.

    Cascade :
        1. GraphQL interception (données les plus riches)
        2. Extraction des scripts embarqués dans le HTML
        3. mbasic.facebook.com (fallback HTML simple)
        4. DOM parsing desktop (fallback ultime)
    """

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
    async def scrape_group(
        self, url: str, post_limit: int = 100, include_top_comments: bool = False
    ) -> dict:
        """Scrape un groupe Facebook public avec cascade de stratégies."""

        logger.info("group_scraper.start", url=url, limit=post_limit)

        # --- Stratégie 1+2 : GraphQL interception + embedded data ---
        result = await self._strategy_graphql(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info(
                "group_scraper.strategy_used",
                strategy="graphql+embedded",
                posts=len(result["posts"]),
            )
            return result

        # --- Stratégie 3 : mbasic.facebook.com ---
        result = await self._strategy_mbasic(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info(
                "group_scraper.strategy_used",
                strategy="mbasic",
                posts=len(result["posts"]),
            )
            return result

        # --- Stratégie 4 : DOM parsing desktop ---
        result = await self._strategy_dom(url, post_limit)
        if result and len(result.get("posts", [])) > 0:
            logger.info(
                "group_scraper.strategy_used",
                strategy="dom",
                posts=len(result["posts"]),
            )
            return result

        logger.warning("group_scraper.all_strategies_failed", url=url)
        return self._empty_group(url, error="all_strategies_failed")

    async def _strategy_graphql(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 1+2 : GraphQL interception + extraction embarquée."""
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            # Attacher l'intercepteur GraphQL
            interceptor = GraphQLInterceptor()
            await interceptor.attach(page)

            if not url.endswith("/"):
                url += "/"

            success = await self._browser.navigate(page, url)
            if not success:
                return None

            content = await page.content()
            if detect_captcha(content):
                logger.warning("group_scraper.captcha", url=url, strategy="graphql")
                return None

            await random_delay()
            await self._dismiss_popups(page)

            # Extraire les données embarquées dans le HTML initial
            extractor = EmbeddedDataExtractor()
            embedded_payloads = extractor.extract_from_html(content)

            # Alimenter l'intercepteur avec les données embarquées
            for payload in embedded_payloads:
                interceptor._extract_from_response(payload)

            # Scroller pour déclencher le chargement GraphQL de posts
            scroll_count = 0
            max_scrolls = min(post_limit, 50)
            while len(interceptor.get_posts()) < post_limit and scroll_count < max_scrolls:
                await human_scroll(page, scrolls=2)
                await random_delay(1.0, 2.5)
                await simulate_mouse_movement(page)
                scroll_count += 1

                # Vérifier si on a assez de posts
                if len(interceptor.get_posts()) >= post_limit:
                    break

            posts_data = interceptor.get_posts()
            group_info = interceptor.get_group_info()

            if not posts_data:
                return None

            # Construire le document final
            group_name = group_info.get("name", "")
            if not group_name:
                group_name = await self._extract_name_from_dom(page)

            posts = self._format_posts(posts_data[:post_limit], group_name, url)

            return {
                "source": "facebook",
                "type": "group",
                "url": url,
                "content": group_name,
                "author": {"name": group_name, "profile_url": url},
                "engagement": {"likes": group_info.get("members", 0), "comments": 0, "shares": 0},
                "metadata": {
                    "group_name": group_name,
                    "description": group_info.get("description", ""),
                    "members": group_info.get("members", 0),
                    "privacy": group_info.get("privacy", "public"),
                    "strategy": "graphql+embedded",
                },
                "scraped_at": now_iso(),
                "raw": {
                    "graphql_responses": len(interceptor.get_raw_responses()),
                    "embedded_payloads": len(embedded_payloads),
                },
                "posts": posts,
            }

        except Exception as e:
            logger.debug("group_scraper.graphql_failed", url=url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    async def _strategy_mbasic(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 3 : mbasic.facebook.com."""
        try:
            result = await self._mbasic.scrape_group_posts(url, limit=post_limit)

            if result.get("error"):
                return None

            posts = result.get("posts", [])
            if not posts:
                return None

            group_info = result.get("group_info", {})
            group_name = group_info.get("name", "")

            return {
                "source": "facebook",
                "type": "group",
                "url": url,
                "content": group_name,
                "author": {"name": group_name, "profile_url": url},
                "engagement": {"likes": group_info.get("members", 0), "comments": 0, "shares": 0},
                "metadata": {
                    "group_name": group_name,
                    "members": group_info.get("members", 0),
                    "privacy": "public",
                    "strategy": "mbasic",
                },
                "scraped_at": now_iso(),
                "raw": {"strategy": "mbasic"},
                "posts": posts,
            }

        except Exception as e:
            logger.debug("group_scraper.mbasic_failed", url=url, error=str(e))
            return None

    async def _strategy_dom(self, url: str, post_limit: int) -> dict | None:
        """Stratégie 4 : DOM parsing desktop classique."""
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
            await simulate_mouse_movement(page)

            group_name = await self._extract_name_from_dom(page)
            members = await self._extract_members_from_dom(page)

            posts = await self._post_scraper.scrape_posts_from_feed(
                page, post_limit, group_name=group_name
            )

            if not posts:
                return None

            return {
                "source": "facebook",
                "type": "group",
                "url": url,
                "content": group_name,
                "author": {"name": group_name, "profile_url": url},
                "engagement": {"likes": members, "comments": 0, "shares": 0},
                "metadata": {
                    "group_name": group_name,
                    "members": members,
                    "privacy": "public",
                    "strategy": "dom",
                },
                "scraped_at": now_iso(),
                "raw": {"strategy": "dom"},
                "posts": posts,
            }

        except Exception as e:
            logger.debug("group_scraper.dom_failed", url=url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    # --- Helpers ---

    def _format_posts(self, raw_posts: list[dict], group_name: str, group_url: str) -> list[dict]:
        """Convertit les posts GraphQL bruts en schéma MongoDB."""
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
                    "page_name": "",
                    "group_name": group_name,
                    "timestamp": p.get("timestamp", ""),
                    "image_url": p.get("image_url", ""),
                    "strategy": "graphql",
                },
                "scraped_at": now_iso(),
                "raw": {"content_length": len(p.get("content", ""))},
            })
        return formatted

    async def _extract_name_from_dom(self, page) -> str:
        for sel in ["h1", "[role='main'] h1", "div[data-pagelet='GroupProfileHeader'] h1"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        return name
            except Exception:
                continue
        return ""

    async def _extract_members_from_dom(self, page) -> int:
        try:
            body_text = await page.inner_text("body")
            for pattern in [r"([\d\s,.]+[KkMm]?)\s*(?:membres?|members?)"]:
                m = re.search(pattern, body_text, re.IGNORECASE)
                if m:
                    return parse_engagement_number(m.group(1))
        except Exception:
            pass
        return 0

    async def _dismiss_popups(self, page) -> None:
        dismiss_selectors = [
            "[data-testid='cookie-policy-manage-dialog-accept-button']",
            "div[role='dialog'] div[aria-label='Fermer']",
            "div[role='dialog'] div[aria-label='Close']",
            "button[data-cookiebanner='accept_button']",
            "div[role='dialog'] button:has-text('Pas maintenant')",
            "div[role='dialog'] button:has-text('Not now')",
        ]
        for sel in dismiss_selectors:
            try:
                btn = await page.query_selector(sel)
                if btn and await btn.is_visible():
                    await btn.click()
                    await random_delay(0.3, 0.8)
            except Exception:
                continue

    def _empty_group(self, url: str, error: str = "") -> dict:
        return {
            "source": "facebook",
            "type": "group",
            "url": url,
            "content": "",
            "author": {"name": "", "profile_url": url},
            "engagement": {"likes": 0, "comments": 0, "shares": 0},
            "metadata": {"group_name": "", "error": error},
            "scraped_at": now_iso(),
            "raw": {"error": error},
            "posts": [],
        }
