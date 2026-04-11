"""Scraper via mbasic.facebook.com — fallback ultime.

Stratégie Apify #3 : mbasic.facebook.com est la version mobile basique
de Facebook, conçue pour les anciens téléphones. Elle sert du HTML pur
sans JavaScript, avec des sélecteurs stables qui changent rarement.

Avantages :
- HTML simple et prévisible
- Pas de JavaScript = pas de détection Playwright
- Sélecteurs très stables dans le temps
- Fonctionne même sans cookies (contenu public limité)

Limitations :
- Contenu plus limité qu'en version desktop
- Pas d'engagement détaillé (réactions par type)
- Pagination manuelle via liens "Voir plus"
"""

import re
import structlog

from scraper.browser import BrowserManager
from utils.helpers import (
    random_delay,
    safe_get_text,
    safe_get_attribute,
    now_iso,
    parse_engagement_number,
    detect_captcha,
)

logger = structlog.get_logger(__name__)

MBASIC_BASE = "https://mbasic.facebook.com"


class MbasicScraper:
    """Scraper utilisant mbasic.facebook.com pour extraire le contenu public.

    Version HTML pure, pas de JavaScript, sélecteurs stables.
    Utilisé comme fallback quand GraphQL et DOM desktop échouent.
    """

    def __init__(self, browser_manager: BrowserManager):
        self._browser = browser_manager

    def _to_mbasic_url(self, url: str) -> str:
        """Convertit une URL Facebook standard en URL mbasic."""
        url = url.replace("www.facebook.com", "mbasic.facebook.com")
        url = url.replace("m.facebook.com", "mbasic.facebook.com")
        url = url.replace("web.facebook.com", "mbasic.facebook.com")
        if "mbasic.facebook.com" not in url:
            url = url.replace("facebook.com", "mbasic.facebook.com")
        return url

    async def scrape_group_posts(
        self, url: str, limit: int = 50, group_name: str = ""
    ) -> dict:
        """Scrape les posts d'un groupe via mbasic."""
        mbasic_url = self._to_mbasic_url(url)
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            success = await self._browser.navigate(page, mbasic_url)
            if not success:
                raise ConnectionError(f"mbasic: impossible de charger {mbasic_url}")

            content = await page.content()
            if detect_captcha(content):
                logger.warning("mbasic_scraper.captcha", url=mbasic_url)
                return {"posts": [], "group_info": {}, "error": "captcha"}

            await random_delay()

            # Extraire le nom du groupe
            if not group_name:
                group_name = await self._extract_group_name(page)

            # Extraire les posts
            posts = []
            pages_scraped = 0
            max_pages = (limit // 5) + 2  # ~5 posts par page mbasic

            while len(posts) < limit and pages_scraped < max_pages:
                new_posts = await self._extract_posts_from_mbasic(page, group_name)
                posts.extend(new_posts)
                pages_scraped += 1

                # Chercher le lien "Voir plus" / "See more posts"
                next_link = await self._find_next_page_link(page)
                if not next_link:
                    break

                success = await self._browser.navigate(page, next_link)
                if not success:
                    break
                await random_delay()

            # Dédupliquer
            seen = set()
            unique_posts = []
            for p in posts:
                key = p["content"][:100]
                if key not in seen:
                    seen.add(key)
                    unique_posts.append(p)

            logger.info(
                "mbasic_scraper.group_complete",
                url=url,
                posts=len(unique_posts),
                pages=pages_scraped,
            )

            return {
                "posts": unique_posts[:limit],
                "group_info": {
                    "name": group_name,
                    "members": await self._extract_member_count(page),
                },
            }

        except Exception as e:
            logger.error("mbasic_scraper.group_error", url=url, error=str(e))
            return {"posts": [], "group_info": {}, "error": str(e)}
        finally:
            await page.close()
            await context.close()

    async def scrape_page_info(self, url: str, limit: int = 50) -> dict:
        """Scrape les infos d'une page Facebook via mbasic."""
        mbasic_url = self._to_mbasic_url(url)
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            success = await self._browser.navigate(page, mbasic_url)
            if not success:
                raise ConnectionError(f"mbasic: impossible de charger {mbasic_url}")

            content = await page.content()
            if detect_captcha(content):
                return {"posts": [], "page_info": {}, "error": "captcha"}

            await random_delay()

            page_name = await self._extract_page_name(page)
            posts = []
            pages_scraped = 0
            max_pages = (limit // 5) + 2

            while len(posts) < limit and pages_scraped < max_pages:
                new_posts = await self._extract_posts_from_mbasic(page, page_name)
                posts.extend(new_posts)
                pages_scraped += 1

                next_link = await self._find_next_page_link(page)
                if not next_link:
                    break
                success = await self._browser.navigate(page, next_link)
                if not success:
                    break
                await random_delay()

            seen = set()
            unique_posts = []
            for p in posts:
                key = p["content"][:100]
                if key not in seen:
                    seen.add(key)
                    unique_posts.append(p)

            return {
                "posts": unique_posts[:limit],
                "page_info": {"name": page_name},
            }

        except Exception as e:
            logger.error("mbasic_scraper.page_error", url=url, error=str(e))
            return {"posts": [], "page_info": {}, "error": str(e)}
        finally:
            await page.close()
            await context.close()

    async def scrape_post_comments(
        self, post_url: str, max_depth: int = 3
    ) -> list[dict]:
        """Scrape les commentaires d'un post via mbasic."""
        mbasic_url = self._to_mbasic_url(post_url)
        context = await self._browser.new_context()
        page = await self._browser.new_page(context)

        try:
            success = await self._browser.navigate(page, mbasic_url)
            if not success:
                raise ConnectionError(f"mbasic: impossible de charger {mbasic_url}")

            content = await page.content()
            if detect_captcha(content):
                return []

            await random_delay()

            comments = await self._extract_comments_mbasic(page, post_url, max_depth)

            logger.info(
                "mbasic_scraper.comments_complete",
                url=post_url,
                count=len(comments),
            )
            return comments

        except Exception as e:
            logger.error("mbasic_scraper.comments_error", url=post_url, error=str(e))
            return []
        finally:
            await page.close()
            await context.close()

    # --- Extraction mbasic ---

    async def _extract_posts_from_mbasic(self, page, source_name: str = "") -> list[dict]:
        """Extrait les posts depuis une page mbasic."""
        posts = []

        # mbasic utilise des <article> ou des <div> avec data-ft
        # Sélecteurs stables pour mbasic
        post_selectors = [
            "article",
            "div[data-ft]",
            "#m_group_stories_container > div > div",
            "div.story_body_container",
        ]

        post_elements = []
        for sel in post_selectors:
            elements = await page.query_selector_all(sel)
            if elements:
                post_elements = elements
                break

        for element in post_elements:
            try:
                post = await self._parse_mbasic_post(element, source_name)
                if post:
                    posts.append(post)
            except Exception as e:
                logger.debug("mbasic_scraper.post_parse_error", error=str(e))
                continue

        return posts

    async def _parse_mbasic_post(self, element, source_name: str) -> dict | None:
        """Parse un post depuis le DOM mbasic."""
        # Texte
        text_parts = []
        for sel in ["div > div > span", "p", "div[data-ft] > span"]:
            parts = await element.query_selector_all(sel)
            for p in parts:
                t = await safe_get_text(p)
                if t and len(t) > 3 and t not in text_parts:
                    text_parts.append(t)

        content = "\n".join(text_parts[:5])
        if not content or len(content) < 5:
            return None

        # Auteur — premier <strong><a> ou <h3><a>
        author_name = ""
        author_url = ""
        for sel in ["strong a", "h3 a"]:
            a = await element.query_selector(sel)
            if a:
                author_name = await safe_get_text(a)
                href = await safe_get_attribute(a, "href")
                if href:
                    if not href.startswith("http"):
                        href = f"{MBASIC_BASE}{href}"
                    author_url = href.split("?")[0]
                break

        # Date — <abbr> contient le timestamp
        timestamp = ""
        abbr = await element.query_selector("abbr")
        if abbr:
            timestamp = await safe_get_text(abbr)

        # URL du post
        post_url = ""
        for sel in [
            "a[href*='/story.php']",
            "a[href*='/permalink/']",
            "a[href*='/posts/']",
        ]:
            a = await element.query_selector(sel)
            if a:
                href = await safe_get_attribute(a, "href")
                if href:
                    if not href.startswith("http"):
                        href = f"{MBASIC_BASE}{href}"
                    post_url = href.split("?")[0]
                    break

        # Engagement — mbasic affiche "X likes", "X comments"
        likes, comments, shares = 0, 0, 0
        full_text = await safe_get_text(element)

        for pattern in [r"(\d[\d,.]*[KkMm]?)\s*(?:like|j.aime|réaction)", r"(\d[\d,.]*[KkMm]?)\s*(?:reaction)"]:
            m = re.search(pattern, full_text, re.IGNORECASE)
            if m:
                likes = parse_engagement_number(m.group(1))
                break

        for pattern in [r"(\d[\d,.]*[KkMm]?)\s*(?:comment)"]:
            m = re.search(pattern, full_text, re.IGNORECASE)
            if m:
                comments = parse_engagement_number(m.group(1))
                break

        for pattern in [r"(\d[\d,.]*[KkMm]?)\s*(?:share|partage)"]:
            m = re.search(pattern, full_text, re.IGNORECASE)
            if m:
                shares = parse_engagement_number(m.group(1))
                break

        return {
            "source": "facebook",
            "type": "post",
            "url": post_url or f"mbasic://post/{hash(content)}",
            "content": content,
            "author": {"name": author_name, "profile_url": author_url},
            "engagement": {"likes": likes, "comments": comments, "shares": shares},
            "metadata": {
                "page_name": source_name,
                "group_name": source_name,
                "timestamp": timestamp,
                "image_url": "",
                "scraped_via": "mbasic",
            },
            "scraped_at": now_iso(),
            "raw": {"content_length": len(content), "has_image": False},
        }

    async def _extract_comments_mbasic(
        self, page, post_url: str, max_depth: int, depth: int = 1, parent_id: str = ""
    ) -> list[dict]:
        """Extrait les commentaires depuis mbasic."""
        comments = []

        # mbasic affiche les commentaires dans des div simples
        comment_selectors = [
            "div[id^='comment_']",
            "div.dw > div",
            "div[data-sigil='comment']",
        ]

        comment_elements = []
        for sel in comment_selectors:
            elements = await page.query_selector_all(sel)
            if elements:
                comment_elements = elements
                break

        for idx, el in enumerate(comment_elements):
            try:
                # Auteur
                author_el = await el.query_selector("a")
                author_name = await safe_get_text(author_el) if author_el else ""
                author_url = await safe_get_attribute(author_el, "href") if author_el else ""
                if author_url and not author_url.startswith("http"):
                    author_url = f"{MBASIC_BASE}{author_url}"

                # Texte
                text = await safe_get_text(el)
                # Nettoyer — retirer le nom d'auteur du début
                if author_name and text.startswith(author_name):
                    text = text[len(author_name):].strip()
                # Retirer les boutons "Like · Reply" de la fin
                text = re.sub(r'\s*(Like|Reply|J.aime|Répondre|Comment).*$', '', text, flags=re.IGNORECASE).strip()

                if not text or len(text) < 2:
                    continue

                comment_id = f"{post_url}#mbasic_comment_{depth}_{idx}"
                comments.append({
                    "source": "facebook",
                    "type": "comment",
                    "url": comment_id,
                    "content": text[:500],
                    "author": {"name": author_name, "profile_url": author_url.split("?")[0]},
                    "engagement": {"likes": 0, "comments": 0, "shares": 0},
                    "metadata": {
                        "post_url": post_url,
                        "depth": depth,
                        "parent_id": parent_id,
                        "scraped_via": "mbasic",
                    },
                    "scraped_at": now_iso(),
                    "raw": {"index": idx, "depth": depth},
                })

            except Exception as e:
                logger.debug("mbasic_scraper.comment_error", error=str(e))
                continue

        # Charger plus de commentaires si bouton dispo
        more_link = await page.query_selector(
            "a[href*='comment_pager'], a:has-text('View more comments'), a:has-text('Voir plus')"
        )
        if more_link and len(comments) < 100:
            href = await safe_get_attribute(more_link, "href")
            if href:
                if not href.startswith("http"):
                    href = f"{MBASIC_BASE}{href}"
                nav_ok = await self._browser.navigate(page, href)
                if nav_ok:
                    await random_delay()
                    more = await self._extract_comments_mbasic(
                        page, post_url, max_depth, depth, parent_id
                    )
                    comments.extend(more)

        return comments

    async def _find_next_page_link(self, page) -> str | None:
        """Trouve le lien de pagination mbasic."""
        next_selectors = [
            "a[href*='bacr']:has-text('See More Posts')",
            "a[href*='bacr']:has-text('Voir plus')",
            "a:has-text('See More Posts')",
            "a:has-text('Voir d\\'autres publications')",
            "a:has-text('Show more')",
            "div#m_group_stories_container + a",
            "a[href*='groupid'][href*='bacr']",
        ]
        for sel in next_selectors:
            try:
                link = await page.query_selector(sel)
                if link:
                    href = await safe_get_attribute(link, "href")
                    if href:
                        if not href.startswith("http"):
                            href = f"{MBASIC_BASE}{href}"
                        return href
            except Exception:
                continue
        return None

    async def _extract_group_name(self, page) -> str:
        """Extrait le nom du groupe depuis mbasic."""
        for sel in ["h1", "title", "#m-group-header h3", "header h3 a"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        return name.replace(" | Facebook", "").strip()
            except Exception:
                continue
        return ""

    async def _extract_page_name(self, page) -> str:
        """Extrait le nom de la page depuis mbasic."""
        for sel in ["h1", "title", "header h3 a", "#m-timeline-cover-section strong"]:
            try:
                el = await page.query_selector(sel)
                if el:
                    name = await safe_get_text(el)
                    if name and len(name) > 1:
                        return name.replace(" | Facebook", "").strip()
            except Exception:
                continue
        return ""

    async def _extract_member_count(self, page) -> int:
        """Extrait le nombre de membres depuis mbasic."""
        try:
            text = await page.inner_text("body")
            for pattern in [
                r"([\d\s,.]+[KkMm]?)\s*(?:members?|membres?)",
            ]:
                m = re.search(pattern, text, re.IGNORECASE)
                if m:
                    return parse_engagement_number(m.group(1))
        except Exception:
            pass
        return 0
