"""Scraper de commentaires Facebook — 3 stratégies en cascade.

Cascade :
1. GraphQL interception — commentaires structurés avec likes, auteur, date
2. mbasic.facebook.com — HTML simple, commentaires accessibles
3. DOM parsing desktop — fallback sur le DOM standard
"""

import re
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from scraper.browser import BrowserManager
from scraper.graphql_interceptor import GraphQLInterceptor
from scraper.data_extractor import EmbeddedDataExtractor
from scraper.mbasic_scraper import MbasicScraper
from utils.helpers import (
    random_delay,
    human_scroll,
    safe_get_text,
    safe_get_attribute,
    now_iso,
    parse_engagement_number,
    detect_captcha,
)
from config import MAX_RETRIES, MAX_COMMENT_DEPTH

logger = structlog.get_logger(__name__)


class CommentScraper:
    """Scrape les commentaires d'un post Facebook avec cascade de stratégies."""

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager
        self._mbasic = MbasicScraper(browser_manager)

    @retry(
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def scrape_comments(
        self, post_url: str, max_depth: int = MAX_COMMENT_DEPTH
    ) -> list[dict]:
        """Scrape les commentaires avec cascade de stratégies."""

        logger.info("comment_scraper.start", url=post_url, depth=max_depth)

        # --- Stratégie 1 : GraphQL interception ---
        comments = await self._strategy_graphql(post_url, max_depth)
        if comments:
            logger.info("comment_scraper.strategy_used", strategy="graphql", count=len(comments))
            return comments

        # --- Stratégie 2 : mbasic ---
        comments = await self._strategy_mbasic(post_url, max_depth)
        if comments:
            logger.info("comment_scraper.strategy_used", strategy="mbasic", count=len(comments))
            return comments

        # --- Stratégie 3 : DOM parsing ---
        comments = await self._strategy_dom(post_url, max_depth)
        if comments:
            logger.info("comment_scraper.strategy_used", strategy="dom", count=len(comments))
            return comments

        logger.warning("comment_scraper.all_strategies_failed", url=post_url)
        return []

    async def _strategy_graphql(self, post_url: str, max_depth: int) -> list[dict] | None:
        """Stratégie 1 : GraphQL interception."""
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            interceptor = GraphQLInterceptor()
            await interceptor.attach(page)

            success = await self._browser.navigate(page, post_url)
            if not success:
                return None

            content = await page.content()
            if detect_captcha(content):
                return None

            await random_delay()
            await self._dismiss_popups(page)

            # Extraire les données embarquées
            extractor = EmbeddedDataExtractor()
            for payload in extractor.extract_from_html(content):
                interceptor._extract_from_response(payload)

            # Expand comments — cliquer sur "Voir plus de commentaires"
            await self._expand_all_comments(page)

            # Scroll pour déclencher le chargement
            for _ in range(5):
                await human_scroll(page, scrolls=1)
                await random_delay(1.0, 2.0)

            raw_comments = interceptor.get_comments()
            if not raw_comments:
                return None

            # Formater
            comments = []
            for idx, c in enumerate(raw_comments):
                comments.append({
                    "source": "facebook",
                    "type": "comment",
                    "url": f"{post_url}#graphql_comment_{c.get('comment_id', idx)}",
                    "content": c.get("content", ""),
                    "author": {
                        "name": c.get("author_name", ""),
                        "profile_url": c.get("author_url", ""),
                    },
                    "engagement": {
                        "likes": c.get("likes", 0),
                        "comments": 0,
                        "shares": 0,
                    },
                    "metadata": {
                        "post_url": post_url,
                        "depth": 1,
                        "parent_id": c.get("parent_id", ""),
                        "timestamp": c.get("timestamp", ""),
                        "strategy": "graphql",
                    },
                    "scraped_at": now_iso(),
                    "raw": {"comment_id": c.get("comment_id", "")},
                })

            return comments

        except Exception as e:
            logger.debug("comment_scraper.graphql_failed", url=post_url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    async def _strategy_mbasic(self, post_url: str, max_depth: int) -> list[dict] | None:
        """Stratégie 2 : mbasic.facebook.com."""
        try:
            comments = await self._mbasic.scrape_post_comments(post_url, max_depth)
            return comments if comments else None
        except Exception as e:
            logger.debug("comment_scraper.mbasic_failed", url=post_url, error=str(e))
            return None

    async def _strategy_dom(self, post_url: str, max_depth: int) -> list[dict] | None:
        """Stratégie 3 : DOM parsing desktop."""
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            success = await self._browser.navigate(page, post_url)
            if not success:
                return None

            content = await page.content()
            if detect_captcha(content):
                return None

            await random_delay()
            await self._dismiss_popups(page)
            await self._expand_all_comments(page)

            comments = await self._extract_comments_dom(page, post_url, max_depth)
            return comments if comments else None

        except Exception as e:
            logger.debug("comment_scraper.dom_failed", url=post_url, error=str(e))
            return None
        finally:
            await page.close()
            await context.close()

    # --- DOM extraction ---

    async def _extract_comments_dom(
        self, page, post_url: str, max_depth: int, depth: int = 1
    ) -> list[dict]:
        """Extrait les commentaires depuis le DOM desktop."""
        comments = []

        comment_selectors = [
            "div[aria-label*='commentaire'] div[role='article']",
            "div[aria-label*='comment'] div[role='article']",
            "ul > li div[role='article']",
        ]

        elements = []
        for sel in comment_selectors:
            elements = await page.query_selector_all(sel)
            if elements:
                break

        for idx, el in enumerate(elements):
            try:
                # Auteur
                author_name = ""
                author_url = ""
                author_el = await el.query_selector("a[role='link'] span, strong a span")
                if author_el:
                    author_name = await safe_get_text(author_el)
                link_el = await el.query_selector("a[role='link']")
                if link_el:
                    author_url = await safe_get_attribute(link_el, "href")
                    if author_url and not author_url.startswith("http"):
                        author_url = f"https://www.facebook.com{author_url}"

                # Texte
                text_parts = []
                for text_el in await el.query_selector_all("div[dir='auto'] span"):
                    t = await safe_get_text(text_el)
                    if t and len(t) > 1 and t != author_name and t not in text_parts:
                        text_parts.append(t)
                content = " ".join(text_parts[:10])
                if not content:
                    continue

                # Likes
                likes = 0
                like_el = await el.query_selector("[aria-label*='réaction'], [aria-label*='reaction']")
                if like_el:
                    label = await safe_get_attribute(like_el, "aria-label")
                    numbers = re.findall(r"(\d[\d,.]*[KkMm]?)", label)
                    if numbers:
                        likes = parse_engagement_number(numbers[0])

                comment_id = f"{post_url}#dom_comment_{depth}_{idx}"
                comments.append({
                    "source": "facebook",
                    "type": "comment",
                    "url": comment_id,
                    "content": content,
                    "author": {"name": author_name, "profile_url": author_url},
                    "engagement": {"likes": likes, "comments": 0, "shares": 0},
                    "metadata": {
                        "post_url": post_url,
                        "depth": depth,
                        "parent_id": "",
                        "strategy": "dom",
                    },
                    "scraped_at": now_iso(),
                    "raw": {"index": idx, "depth": depth},
                })

                # Replies si depth < max
                if depth < max_depth:
                    reply_btn = await el.query_selector(
                        "div[role='button'] span:has-text('réponse'), "
                        "div[role='button'] span:has-text('repl')"
                    )
                    if reply_btn:
                        try:
                            await reply_btn.click()
                            await random_delay(1.0, 2.0)
                        except Exception:
                            pass

            except Exception as e:
                logger.debug("comment_scraper.dom_extract_error", error=str(e))
                continue

        return comments

    # --- Shared helpers ---

    async def _expand_all_comments(self, page) -> None:
        """Clique sur les boutons 'Voir plus de commentaires'."""
        expand_selectors = [
            "div[role='button'] span:has-text('Voir plus de commentaires')",
            "div[role='button'] span:has-text('View more comments')",
            "div[role='button'] span:has-text('plus de commentaires')",
            "div[role='button'] span:has-text('more comments')",
        ]
        for _ in range(15):
            clicked = False
            for sel in expand_selectors:
                try:
                    buttons = await page.query_selector_all(sel)
                    for btn in buttons:
                        if await btn.is_visible():
                            await btn.click()
                            await random_delay(1.0, 2.5)
                            clicked = True
                            break
                except Exception:
                    continue
                if clicked:
                    break
            if not clicked:
                break

    async def _dismiss_popups(self, page) -> None:
        for sel in [
            "[data-testid='cookie-policy-manage-dialog-accept-button']",
            "div[role='dialog'] div[aria-label='Fermer']",
            "div[role='dialog'] div[aria-label='Close']",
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
