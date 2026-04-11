"""Scraper de pages Facebook publiques."""

import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from scraper.browser import BrowserManager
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
    """Scrape les métadonnées et posts d'une page Facebook publique.

    Données extraites :
        - Nom, description, catégorie
        - Nombre de followers et likes
        - Site web, email
        - N derniers posts avec engagement
    """

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager
        self._post_scraper = PostScraper(browser_manager)

    @retry(
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def scrape_page(self, url: str, post_limit: int = 50) -> dict:
        """Scrape une page Facebook publique complète.

        Args:
            url: URL de la page Facebook.
            post_limit: Nombre max de posts à récupérer.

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

            # Vérifier captcha
            content = await page.content()
            if detect_captcha(content):
                logger.warning("page_scraper.captcha_detected", url=url)
                return self._empty_page(url, error="captcha_detected")

            await random_delay()
            await simulate_mouse_movement(page)

            # Fermer les popups de login si présents
            await self._dismiss_login_popup(page)

            # Extraire les métadonnées
            page_data = await self._extract_metadata(page, url)

            # Scroll et extraire les posts
            if post_limit > 0:
                posts = await self._post_scraper.scrape_posts_from_feed(
                    page, post_limit, page_name=page_data.get("content", "")
                )
                page_data["posts"] = posts
                page_data["raw"]["post_count_scraped"] = len(posts)

            logger.info(
                "page_scraper.success",
                url=url,
                name=page_data.get("content"),
                posts=len(page_data.get("posts", [])),
            )

            return page_data

        except Exception as e:
            logger.error("page_scraper.error", url=url, error=str(e))
            raise
        finally:
            await page.close()
            await context.close()

    async def _extract_metadata(self, page, url: str) -> dict:
        """Extrait les métadonnées de la page."""
        data = {
            "source": "facebook",
            "type": "page",
            "url": url,
            "content": "",
            "author": {"name": "", "profile_url": url},
            "engagement": {"likes": 0, "comments": 0, "shares": 0},
            "metadata": {
                "page_name": "",
                "description": "",
                "category": "",
                "website": "",
                "email": "",
                "followers": 0,
                "likes": 0,
            },
            "scraped_at": now_iso(),
            "raw": {},
            "posts": [],
        }

        # --- Nom de la page ---
        name_selectors = [
            "h1",
            "[role='main'] h1",
            "div[data-pagelet='ProfileActions'] ~ div h1",
            "span.x1heor9g",
        ]
        for sel in name_selectors:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        data["content"] = name
                        data["metadata"]["page_name"] = name
                        data["author"]["name"] = name
                        break
            except Exception:
                continue

        # --- Catégorie ---
        # Facebook affiche souvent la catégorie sous le nom
        category_selectors = [
            "div[data-pagelet='ProfileTilesFeed'] a span",
            "a[href*='/pages/category/'] span",
            "div.x1yztbdb span a",
        ]
        for sel in category_selectors:
            try:
                el = await page.query_selector(sel)
                if el:
                    cat = await safe_get_text(el)
                    if cat and len(cat) > 1:
                        data["metadata"]["category"] = cat
                        break
            except Exception:
                continue

        # --- Likes et followers ---
        # Chercher dans le texte de la page
        try:
            page_text = await page.inner_text("body")

            # Patterns pour likes de la page
            import re

            likes_patterns = [
                r"([\d\s,.]+[KkMm]?)\s*(?:personnes?\s+aiment|J[\'\u2019]aime|likes?)",
                r"([\d\s,.]+[KkMm]?)\s*(?:people\s+like)",
            ]
            for pattern in likes_patterns:
                match = re.search(pattern, page_text)
                if match:
                    data["metadata"]["likes"] = parse_engagement_number(match.group(1))
                    data["engagement"]["likes"] = data["metadata"]["likes"]
                    break

            # Patterns pour followers
            follower_patterns = [
                r"([\d\s,.]+[KkMm]?)\s*(?:abonn[eé]s?|followers?|personnes?\s+suivent)",
                r"([\d\s,.]+[KkMm]?)\s*(?:people\s+follow)",
            ]
            for pattern in follower_patterns:
                match = re.search(pattern, page_text)
                if match:
                    data["metadata"]["followers"] = parse_engagement_number(match.group(1))
                    break

        except Exception as e:
            logger.debug("page_scraper.engagement_parse_error", error=str(e))

        # --- Section "À propos" / "About" ---
        about_url = url.rstrip("/") + "/about"
        about_page = await self._browser.new_page()
        try:
            about_success = await self._browser.navigate(about_page, about_url)
            if about_success:
                await random_delay()
                await self._dismiss_login_popup(about_page)
                about_data = await self._extract_about_info(about_page)
                data["metadata"].update(about_data)
                data["raw"]["about_scraped"] = True
        except Exception as e:
            logger.debug("page_scraper.about_error", error=str(e))
        finally:
            await about_page.close()

        return data

    async def _extract_about_info(self, page) -> dict:
        """Extrait les informations de la section 'À propos'."""
        info = {}

        try:
            body_text = await page.inner_text("body")

            # Description
            desc_selectors = [
                "div[data-pagelet='page_about'] span",
                "div[data-pagelet='ProfileTilesFeed_0'] div span",
            ]
            for sel in desc_selectors:
                try:
                    el = await page.query_selector(sel)
                    if el:
                        desc = await safe_get_text(el)
                        if desc and len(desc) > 10:
                            info["description"] = desc
                            break
                except Exception:
                    continue

            # Website
            website_els = await page.query_selector_all("a[href*='l.facebook.com/l.php']")
            for el in website_els:
                href = await safe_get_attribute(el, "href")
                if href and "facebook.com" not in href.split("u=")[-1]:
                    import urllib.parse
                    parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                    if "u" in parsed:
                        info["website"] = parsed["u"][0]
                        break

            # Email (chercher dans le texte)
            import re
            email_match = re.search(
                r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", body_text
            )
            if email_match:
                info["email"] = email_match.group(0)

        except Exception as e:
            logger.debug("page_scraper.about_extract_error", error=str(e))

        return info

    async def _dismiss_login_popup(self, page) -> None:
        """Ferme les popups de connexion Facebook."""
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
                    await random_delay(0.5, 1.0)
                    logger.debug("page_scraper.popup_dismissed", selector=sel)
            except Exception:
                continue

    def _empty_page(self, url: str, error: str = "") -> dict:
        """Retourne un document page vide en cas d'erreur."""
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
