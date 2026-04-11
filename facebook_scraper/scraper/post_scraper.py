"""Scraper de posts Facebook depuis un feed (page ou groupe)."""

import re
import structlog

from scraper.browser import BrowserManager
from utils.helpers import (
    random_delay,
    human_scroll,
    simulate_mouse_movement,
    safe_get_text,
    safe_get_attribute,
    now_iso,
    parse_engagement_number,
    scroll_to_bottom,
)

logger = structlog.get_logger(__name__)

# Sélecteurs CSS pour les éléments de post Facebook
# Facebook utilise des classes dynamiques, on cible les attributs data et rôles ARIA stables
POST_SELECTORS = {
    "feed_container": "[role='feed'], [data-pagelet='ProfileTimeline'], [data-pagelet*='Feed']",
    "post_wrapper": "[role='article']",
    "post_text": "[data-ad-preview='message'] span, div[data-ad-comet-preview='message'] span, div[dir='auto']",
    "author_name": "strong a, h3 strong a, h4 strong a, a[role='link'] strong span, a[role='link'] span",
    "author_link": "h3 a, h4 a, a[role='link'][tabindex='0']",
    "timestamp": "abbr, a[role='link'] span[id]",
    "reactions": "[aria-label*='réaction'], [aria-label*='reaction'], [aria-label*='J\\'aime'], [aria-label*='Like']",
    "comment_count": "a[role='button'] span:has-text('comment')",
    "share_count": "a[role='button'] span:has-text('partage'), a[role='button'] span:has-text('share')",
    "image": "img[src*='scontent'], img[data-visualcompletion='media-vc-image']",
    "link": "a[role='link'][target='_blank']",
}


class PostScraper:
    """Extrait les posts depuis un feed Facebook (page ou groupe).

    Scroll progressivement le feed et collecte les posts visibles
    jusqu'à atteindre la limite demandée.
    """

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager

    async def scrape_posts_from_feed(
        self,
        page,
        limit: int = 50,
        page_name: str = "",
        group_name: str = "",
    ) -> list[dict]:
        """Scrape les posts visibles dans le feed courant.

        Args:
            page: Page Playwright avec le feed chargé.
            limit: Nombre max de posts à collecter.
            page_name: Nom de la page source (si applicable).
            group_name: Nom du groupe source (si applicable).

        Returns:
            Liste de documents post conformes au schéma MongoDB.
        """
        posts = []
        seen_texts = set()
        scroll_attempts = 0
        max_scroll_attempts = limit * 2  # Ratio scroll/post raisonnable

        logger.info("post_scraper.start", limit=limit)

        while len(posts) < limit and scroll_attempts < max_scroll_attempts:
            # Collecter les articles visibles
            articles = await page.query_selector_all(POST_SELECTORS["post_wrapper"])

            for article in articles:
                if len(posts) >= limit:
                    break

                try:
                    post = await self._extract_post(article, page_name, group_name)
                    if post and post["content"] and post["content"] not in seen_texts:
                        seen_texts.add(post["content"])
                        posts.append(post)
                        logger.debug(
                            "post_scraper.post_found",
                            total=len(posts),
                            preview=post["content"][:80],
                        )
                except Exception as e:
                    logger.debug("post_scraper.extract_error", error=str(e))
                    continue

            # Scroll pour charger plus de posts
            await human_scroll(page, scrolls=2)
            await random_delay()
            await simulate_mouse_movement(page)
            scroll_attempts += 1

        logger.info("post_scraper.complete", total=len(posts), scrolls=scroll_attempts)
        return posts

    async def _extract_post(
        self, article, page_name: str = "", group_name: str = ""
    ) -> dict | None:
        """Extrait les données d'un article/post unique."""
        # --- Texte du post ---
        content = ""
        text_elements = await article.query_selector_all("div[dir='auto']")
        text_parts = []
        for el in text_elements:
            text = await safe_get_text(el)
            if text and len(text) > 5 and text not in text_parts:
                text_parts.append(text)
        content = "\n".join(text_parts[:5])  # Limiter pour éviter le bruit

        if not content or len(content) < 3:
            return None

        # --- Auteur ---
        author_name = ""
        author_url = ""
        for sel in ["h3 a", "h4 a", "strong a"]:
            try:
                author_el = await article.query_selector(sel)
                if author_el:
                    author_name = await safe_get_text(author_el)
                    author_url = await safe_get_attribute(author_el, "href")
                    if author_name:
                        break
            except Exception:
                continue

        # Nettoyer l'URL auteur
        if author_url and not author_url.startswith("http"):
            author_url = f"https://www.facebook.com{author_url}"

        # --- Date ---
        timestamp = ""
        time_selectors = [
            "abbr",
            "a[href*='/posts/'] span",
            "a[href*='/permalink/'] span",
            "span[id] a",
        ]
        for sel in time_selectors:
            try:
                time_el = await article.query_selector(sel)
                if time_el:
                    timestamp = await safe_get_text(time_el)
                    if timestamp:
                        break
            except Exception:
                continue

        # --- URL du post ---
        post_url = ""
        link_selectors = [
            "a[href*='/posts/']",
            "a[href*='/permalink/']",
            "a[href*='/photos/']",
            "a[href*='/videos/']",
        ]
        for sel in link_selectors:
            try:
                link_el = await article.query_selector(sel)
                if link_el:
                    href = await safe_get_attribute(link_el, "href")
                    if href:
                        if not href.startswith("http"):
                            href = f"https://www.facebook.com{href}"
                        # Nettoyer les paramètres de tracking
                        post_url = href.split("?")[0]
                        break
            except Exception:
                continue

        # --- Engagement ---
        likes, comments, shares = await self._extract_engagement(article)

        # --- Image ---
        image_url = ""
        try:
            img_el = await article.query_selector("img[src*='scontent']")
            if img_el:
                image_url = await safe_get_attribute(img_el, "src")
        except Exception:
            pass

        return {
            "source": "facebook",
            "type": "post",
            "url": post_url or f"https://www.facebook.com/post/{hash(content)}",
            "content": content,
            "author": {
                "name": author_name,
                "profile_url": author_url,
            },
            "engagement": {
                "likes": likes,
                "comments": comments,
                "shares": shares,
            },
            "metadata": {
                "page_name": page_name,
                "group_name": group_name,
                "timestamp": timestamp,
                "image_url": image_url,
            },
            "scraped_at": now_iso(),
            "raw": {
                "content_length": len(content),
                "has_image": bool(image_url),
            },
        }

    async def _extract_engagement(self, article) -> tuple[int, int, int]:
        """Extrait likes, commentaires et partages d'un post."""
        likes = 0
        comments = 0
        shares = 0

        # Nombre compact : "1,2K", "3.4M", "125", "1 042" — pas de lettres avant
        _NUM = r"(?<![a-zA-ZÀ-ÿ])(\d[\d.,\s]*[KkMm]?)"

        try:
            # --- Likes via aria-label (source la plus fiable) ---
            reaction_els = await article.query_selector_all(
                "[aria-label*='réaction'], [aria-label*='reaction']"
            )
            for el in reaction_els:
                label = await safe_get_attribute(el, "aria-label")
                if label:
                    numbers = re.findall(r"(\d[\d.,]*[KkMm]?)", label)
                    if numbers:
                        likes = max(likes, parse_engagement_number(numbers[0]))

            # --- Fallback likes via texte ---
            if likes == 0:
                all_text = await article.inner_text()
                for pattern in [
                    _NUM + r"\s*(?:réaction|reaction)",
                    _NUM + r"\s*(?:J[\'\u2019]aime)",
                ]:
                    match = re.search(pattern, all_text)
                    if match:
                        likes = parse_engagement_number(match.group(1))
                        break

            # --- Commentaires & partages via spans dédiés ---
            # Chercher les spans individuellement pour éviter la pollution inter-articles
            spans = await article.query_selector_all(
                "a[role='button'] span, span[role='toolbar'] span, div > span"
            )
            for span in spans:
                span_text = await safe_get_text(span)
                if not span_text or len(span_text) > 50:
                    continue

                span_lower = span_text.lower()

                if comments == 0 and ("comment" in span_lower or "commentaire" in span_lower):
                    m = re.search(r"(\d[\d.,\s]*[KkMm]?)", span_text)
                    if m:
                        comments = parse_engagement_number(m.group(1))

                elif shares == 0 and ("partage" in span_lower or "share" in span_lower):
                    m = re.search(r"(\d[\d.,\s]*[KkMm]?)", span_text)
                    if m:
                        shares = parse_engagement_number(m.group(1))

        except Exception as e:
            logger.debug("post_scraper.engagement_error", error=str(e))

        return likes, comments, shares
