"""Scraper de groupes Facebook publics."""

import re
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from scraper.browser import BrowserManager
from scraper.post_scraper import PostScraper
from scraper.comment_scraper import CommentScraper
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


class GroupScraper:
    """Scrape les métadonnées et posts d'un groupe Facebook public.

    Données extraites :
        - Nom du groupe, description, nombre de membres
        - Posts récents avec auteur, texte, date, engagement
        - Top commentaires de chaque post
    """

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager
        self._post_scraper = PostScraper(browser_manager)
        self._comment_scraper = CommentScraper(browser_manager)

    @retry(
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def scrape_group(
        self, url: str, post_limit: int = 100, include_top_comments: bool = True
    ) -> dict:
        """Scrape un groupe Facebook public.

        Args:
            url: URL du groupe Facebook.
            post_limit: Nombre max de posts à récupérer.
            include_top_comments: Inclure les top commentaires de chaque post.

        Returns:
            Document structuré conforme au schéma MongoDB.
        """
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            # Normaliser l'URL
            if not url.endswith("/"):
                url = url + "/"

            success = await self._browser.navigate(page, url)
            if not success:
                raise ConnectionError(f"Impossible de charger {url}")

            content = await page.content()
            if detect_captcha(content):
                logger.warning("group_scraper.captcha_detected", url=url)
                return self._empty_group(url, error="captcha_detected")

            await random_delay()
            await self._dismiss_popups(page)
            await simulate_mouse_movement(page)

            # Extraire les métadonnées du groupe
            group_data = await self._extract_group_metadata(page, url)

            # Scraper les posts du feed
            posts = await self._post_scraper.scrape_posts_from_feed(
                page, post_limit, group_name=group_data["metadata"].get("group_name", "")
            )

            # Optionnel : top commentaires pour chaque post
            if include_top_comments:
                for post in posts:
                    if post.get("url") and post["url"].startswith("http"):
                        try:
                            top_comments = await self._get_top_comments(post["url"])
                            post["top_comments"] = top_comments
                        except Exception as e:
                            logger.debug(
                                "group_scraper.top_comments_error",
                                post_url=post["url"],
                                error=str(e),
                            )
                            post["top_comments"] = []

            group_data["posts"] = posts
            group_data["raw"]["post_count_scraped"] = len(posts)

            logger.info(
                "group_scraper.success",
                url=url,
                name=group_data["metadata"].get("group_name"),
                posts=len(posts),
            )

            return group_data

        except Exception as e:
            logger.error("group_scraper.error", url=url, error=str(e))
            raise
        finally:
            await page.close()
            await context.close()

    async def _extract_group_metadata(self, page, url: str) -> dict:
        """Extrait les métadonnées du groupe."""
        data = {
            "source": "facebook",
            "type": "group",
            "url": url,
            "content": "",
            "author": {"name": "", "profile_url": url},
            "engagement": {"likes": 0, "comments": 0, "shares": 0},
            "metadata": {
                "group_name": "",
                "description": "",
                "members": 0,
                "privacy": "public",
                "created_at": "",
            },
            "scraped_at": now_iso(),
            "raw": {},
            "posts": [],
        }

        # --- Nom du groupe ---
        name_selectors = [
            "h1",
            "[role='main'] h1",
            "div[data-pagelet='GroupProfileHeader'] h1",
            "a[href*='/groups/'] h1 span",
        ]
        for sel in name_selectors:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        data["content"] = name
                        data["metadata"]["group_name"] = name
                        data["author"]["name"] = name
                        break
            except Exception:
                continue

        # --- Membres ---
        try:
            body_text = await page.inner_text("body")

            member_patterns = [
                r"([\d\s,.]+[KkMm]?)\s*(?:membres?|members?)",
                r"([\d\s,.]+[KkMm]?)\s*(?:personnes?)",
            ]
            for pattern in member_patterns:
                match = re.search(pattern, body_text)
                if match:
                    data["metadata"]["members"] = parse_engagement_number(match.group(1))
                    data["engagement"]["likes"] = data["metadata"]["members"]
                    break

            # Privacy
            if "privé" in body_text.lower() or "private" in body_text.lower():
                data["metadata"]["privacy"] = "private"

        except Exception as e:
            logger.debug("group_scraper.members_parse_error", error=str(e))

        # --- Description (section À propos) ---
        about_url = url.rstrip("/") + "/about"
        about_page = await self._browser.new_page()
        try:
            about_success = await self._browser.navigate(about_page, about_url)
            if about_success:
                await random_delay()
                await self._dismiss_popups(about_page)

                desc_selectors = [
                    "div[data-pagelet] div[dir='auto']",
                    "div[role='main'] div[dir='auto'] span",
                ]
                for sel in desc_selectors:
                    try:
                        el = await about_page.query_selector(sel)
                        if el:
                            desc = await safe_get_text(el)
                            if desc and len(desc) > 10:
                                data["metadata"]["description"] = desc
                                break
                    except Exception:
                        continue
        except Exception as e:
            logger.debug("group_scraper.about_error", error=str(e))
        finally:
            await about_page.close()

        return data

    async def _get_top_comments(self, post_url: str, limit: int = 5) -> list[dict]:
        """Récupère les top commentaires d'un post (depth 1 uniquement)."""
        try:
            all_comments = await self._comment_scraper.scrape_comments(
                post_url, max_depth=1
            )
            # Trier par likes et limiter
            sorted_comments = sorted(
                all_comments,
                key=lambda c: c.get("engagement", {}).get("likes", 0),
                reverse=True,
            )
            return sorted_comments[:limit]
        except Exception:
            return []

    async def _dismiss_popups(self, page) -> None:
        """Ferme les popups de connexion et cookies."""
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
        """Retourne un document groupe vide en cas d'erreur."""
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
