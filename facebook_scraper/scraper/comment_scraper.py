"""Scraper de commentaires Facebook avec support de profondeur (replies nested)."""

import re
import structlog
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from scraper.browser import BrowserManager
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
from config import MAX_RETRIES, MAX_COMMENT_DEPTH

logger = structlog.get_logger(__name__)


class CommentScraper:
    """Scrape les commentaires d'un post Facebook jusqu'à N niveaux de profondeur.

    Niveaux :
        1 - Commentaires racine
        2 - Réponses aux commentaires
        3 - Réponses aux réponses (nested replies)
    """

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager

    @retry(
        stop=stop_after_attempt(MAX_RETRIES),
        wait=wait_exponential(multiplier=2, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def scrape_comments(
        self, post_url: str, max_depth: int = MAX_COMMENT_DEPTH
    ) -> list[dict]:
        """Scrape tous les commentaires d'un post avec profondeur.

        Args:
            post_url: URL du post Facebook.
            max_depth: Profondeur max (1=racine, 2=réponses, 3=nested).

        Returns:
            Liste plate de documents commentaire avec champ 'depth' et 'parent_id'.
        """
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            success = await self._browser.navigate(page, post_url)
            if not success:
                raise ConnectionError(f"Impossible de charger {post_url}")

            content = await page.content()
            if detect_captcha(content):
                logger.warning("comment_scraper.captcha_detected", url=post_url)
                return []

            await random_delay()
            await self._dismiss_popups(page)

            # Charger tous les commentaires visibles
            await self._expand_all_comments(page)

            # Extraire les commentaires racine (depth=1)
            comments = await self._extract_comments_at_depth(
                page, post_url, depth=1, max_depth=max_depth
            )

            logger.info(
                "comment_scraper.complete",
                url=post_url,
                total=len(comments),
                max_depth=max_depth,
            )
            return comments

        except Exception as e:
            logger.error("comment_scraper.error", url=post_url, error=str(e))
            raise
        finally:
            await page.close()
            await context.close()

    async def _expand_all_comments(self, page) -> None:
        """Clique sur tous les boutons 'Voir plus de commentaires' / 'View more comments'."""
        expand_selectors = [
            "div[role='button'] span:has-text('Voir plus de commentaires')",
            "div[role='button'] span:has-text('View more comments')",
            "div[role='button'] span:has-text('Afficher')",
            "div[role='button'] span:has-text('plus de commentaires')",
            "div[role='button'] span:has-text('more comments')",
        ]

        max_expand_clicks = 20
        click_count = 0

        for _ in range(max_expand_clicks):
            clicked = False
            for sel in expand_selectors:
                try:
                    buttons = await page.query_selector_all(sel)
                    for btn in buttons:
                        if await btn.is_visible():
                            await btn.click()
                            await random_delay(1.0, 2.5)
                            clicked = True
                            click_count += 1
                            break
                except Exception:
                    continue
                if clicked:
                    break

            if not clicked:
                break

        if click_count > 0:
            logger.debug("comment_scraper.comments_expanded", clicks=click_count)

    async def _extract_comments_at_depth(
        self,
        page,
        post_url: str,
        depth: int,
        max_depth: int,
        parent_id: str = "",
    ) -> list[dict]:
        """Extrait les commentaires à un niveau de profondeur donné."""
        comments = []

        # Sélecteurs pour les blocs de commentaires
        # Les commentaires Facebook sont des div avec role et structure imbriquée
        comment_selectors = [
            "div[aria-label*='commentaire'], div[aria-label*='comment']",
            "ul > li > div[role='article']",
            "div[data-testid='UFI2Comment/root_depth_0']",
        ]

        comment_elements = []
        for sel in comment_selectors:
            try:
                elements = await page.query_selector_all(sel)
                if elements:
                    comment_elements = elements
                    break
            except Exception:
                continue

        # Fallback : chercher tous les éléments avec le pattern commentaire
        if not comment_elements:
            comment_elements = await page.query_selector_all(
                "div[role='article'][aria-label]"
            )

        for idx, element in enumerate(comment_elements):
            try:
                comment = await self._extract_single_comment(
                    element, post_url, depth, parent_id, idx
                )
                if comment:
                    comments.append(comment)

                    # Si on n'a pas atteint la profondeur max, chercher les réponses
                    if depth < max_depth:
                        # Cliquer sur "Voir les réponses" / "View replies"
                        await self._expand_replies(element)

                        replies = await self._extract_replies(
                            element,
                            post_url,
                            depth + 1,
                            max_depth,
                            parent_id=comment["url"],
                        )
                        comments.extend(replies)

            except Exception as e:
                logger.debug(
                    "comment_scraper.comment_extract_error",
                    depth=depth,
                    index=idx,
                    error=str(e),
                )
                continue

        return comments

    async def _extract_single_comment(
        self, element, post_url: str, depth: int, parent_id: str, index: int
    ) -> dict | None:
        """Extrait les données d'un commentaire unique."""
        # --- Auteur ---
        author_name = ""
        author_url = ""
        try:
            author_el = await element.query_selector("a[role='link'] span, a > strong span")
            if author_el:
                author_name = await safe_get_text(author_el)
            link_el = await element.query_selector("a[role='link']")
            if link_el:
                author_url = await safe_get_attribute(link_el, "href")
                if author_url and not author_url.startswith("http"):
                    author_url = f"https://www.facebook.com{author_url}"
        except Exception:
            pass

        # --- Texte ---
        content = ""
        try:
            text_els = await element.query_selector_all("div[dir='auto'] span")
            parts = []
            for el in text_els:
                t = await safe_get_text(el)
                if t and len(t) > 1 and t != author_name and t not in parts:
                    parts.append(t)
            content = " ".join(parts[:10])
        except Exception:
            pass

        if not content:
            return None

        # --- Date ---
        timestamp = ""
        try:
            time_el = await element.query_selector("abbr, a[role='link'] span[id]")
            if time_el:
                timestamp = await safe_get_text(time_el)
        except Exception:
            pass

        # --- Likes ---
        likes = 0
        try:
            like_el = await element.query_selector(
                "[aria-label*='réaction'], [aria-label*='reaction'], [aria-label*='J\\'aime']"
            )
            if like_el:
                label = await safe_get_attribute(like_el, "aria-label")
                numbers = re.findall(r"(\d[\d\s,.]*[KkMm]?)", label)
                if numbers:
                    likes = parse_engagement_number(numbers[0])
        except Exception:
            pass

        comment_id = f"{post_url}#comment_{depth}_{index}"

        return {
            "source": "facebook",
            "type": "comment",
            "url": comment_id,
            "content": content,
            "author": {
                "name": author_name,
                "profile_url": author_url,
            },
            "engagement": {
                "likes": likes,
                "comments": 0,
                "shares": 0,
            },
            "metadata": {
                "post_url": post_url,
                "depth": depth,
                "parent_id": parent_id,
                "timestamp": timestamp,
            },
            "scraped_at": now_iso(),
            "raw": {
                "index": index,
                "depth": depth,
            },
        }

    async def _expand_replies(self, comment_element) -> None:
        """Clique sur 'Voir les réponses' dans un commentaire."""
        reply_selectors = [
            "div[role='button'] span:has-text('réponse')",
            "div[role='button'] span:has-text('repl')",
            "div[role='button'] span:has-text('Voir')",
        ]
        for sel in reply_selectors:
            try:
                btn = await comment_element.query_selector(sel)
                if btn and await btn.is_visible():
                    await btn.click()
                    await random_delay(1.0, 2.0)
                    break
            except Exception:
                continue

    async def _extract_replies(
        self,
        parent_element,
        post_url: str,
        depth: int,
        max_depth: int,
        parent_id: str,
    ) -> list[dict]:
        """Extrait les réponses imbriquées sous un commentaire."""
        replies = []

        # Les réponses sont souvent dans un sous-conteneur ul/li
        reply_containers = await parent_element.query_selector_all(
            "ul > li div[role='article'], div[role='article']"
        )

        for idx, reply_el in enumerate(reply_containers):
            try:
                reply = await self._extract_single_comment(
                    reply_el, post_url, depth, parent_id, idx
                )
                if reply:
                    replies.append(reply)

                    # Continuer en profondeur si possible
                    if depth < max_depth:
                        await self._expand_replies(reply_el)
                        nested = await self._extract_replies(
                            reply_el,
                            post_url,
                            depth + 1,
                            max_depth,
                            parent_id=reply["url"],
                        )
                        replies.extend(nested)
            except Exception:
                continue

        return replies

    async def _dismiss_popups(self, page) -> None:
        """Ferme les popups de connexion."""
        dismiss_selectors = [
            "[data-testid='cookie-policy-manage-dialog-accept-button']",
            "div[role='dialog'] div[aria-label='Fermer']",
            "div[role='dialog'] div[aria-label='Close']",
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
