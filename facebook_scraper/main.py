#!/usr/bin/env python3
"""Point d'entrée CLI du scraper Facebook.

Usage :
    python main.py --mode page --url https://facebook.com/PageName --limit 50
    python main.py --mode comments --url https://facebook.com/posts/123 --depth 3
    python main.py --mode group --url https://facebook.com/groups/xyz --limit 100
    python main.py --mode batch --file groups_urls.txt --limit 50
    python main.py --mode page --url https://facebook.com/PageName --proxy http://user:pass@host:port
"""

import argparse
import asyncio
import sys
import structlog

from config import (
    DEFAULT_LIMIT,
    DEFAULT_PROXY,
    MAX_COMMENT_DEPTH,
    COOKIES_FILE,
    LOG_LEVEL,
)
from utils.helpers import setup_logging
from utils.proxy_manager import ProxyManager
from utils.session_manager import SessionManager
from scraper.browser import BrowserManager
from scraper.page_scraper import PageScraper
from scraper.comment_scraper import CommentScraper
from scraper.group_scraper import GroupScraper
from scraper.batch_runner import BatchRunner
from storage.mongo_client import MongoStorage

logger = structlog.get_logger(__name__)


def parse_args() -> argparse.Namespace:
    """Parse les arguments CLI."""
    parser = argparse.ArgumentParser(
        description="Facebook Public Content Scraper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples :
  python main.py --mode page --url https://facebook.com/PageName --limit 50
  python main.py --mode comments --url https://facebook.com/posts/123 --depth 3
  python main.py --mode group --url https://facebook.com/groups/xyz --limit 100
  python main.py --mode batch --file groups_urls.txt --limit 50
  python main.py --mode batch --file groups_urls.txt --limit 50 --batch-type page
  python main.py --mode page --url https://facebook.com/PageName --proxy http://user:pass@host:port
  python main.py --mode page --url https://facebook.com/PageName --cookies cookies.json
  python main.py --mode page --url https://facebook.com/PageName --no-mongo
        """,
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["page", "comments", "group", "batch"],
        help="Mode de scraping : page, comments, group, batch",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=None,
        help="URL Facebook à scraper (requis sauf en mode batch)",
    )
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Fichier d'URLs pour le mode batch (une URL par ligne)",
    )
    parser.add_argument(
        "--batch-type",
        type=str,
        default="group",
        choices=["group", "page"],
        help="Type de scraping en mode batch (défaut: group)",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Ne pas reprendre depuis la progression précédente (mode batch)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Nombre max de posts à récupérer (défaut: {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=MAX_COMMENT_DEPTH,
        help=f"Profondeur des commentaires (1-3, défaut: {MAX_COMMENT_DEPTH})",
    )
    parser.add_argument(
        "--proxy",
        type=str,
        default=DEFAULT_PROXY,
        help="URL du proxy (http://user:pass@host:port)",
    )
    parser.add_argument(
        "--proxy-list",
        type=str,
        default=None,
        help="Fichier contenant une liste de proxies (un par ligne)",
    )
    parser.add_argument(
        "--cookies",
        type=str,
        default=COOKIES_FILE,
        help=f"Fichier de cookies Facebook JSON (défaut: {COOKIES_FILE})",
    )
    parser.add_argument(
        "--no-mongo",
        action="store_true",
        help="Ne pas sauvegarder en MongoDB (print JSON stdout)",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default=LOG_LEVEL,
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help=f"Niveau de log (défaut: {LOG_LEVEL})",
    )

    args = parser.parse_args()

    # Validation croisée des arguments
    if args.mode == "batch" and not args.file:
        parser.error("--file est requis en mode batch")
    if args.mode != "batch" and not args.url:
        parser.error("--url est requis en mode page, comments et group")

    return args


def load_proxy_list(filepath: str) -> list[str]:
    """Charge une liste de proxies depuis un fichier."""
    try:
        with open(filepath, "r") as f:
            return [line.strip() for line in f if line.strip() and not line.startswith("#")]
    except FileNotFoundError:
        logger.error("main.proxy_file_not_found", path=filepath)
        return []


async def run_page_mode(
    browser: BrowserManager, storage: MongoStorage | None, url: str, limit: int
) -> dict:
    """Exécute le scraping d'une page Facebook."""
    scraper = PageScraper(browser)
    result = await scraper.scrape_page(url, post_limit=limit)

    if storage and result.get("content"):
        page_doc = {k: v for k, v in result.items() if k != "posts"}
        storage.upsert_page(page_doc)

        posts = result.get("posts", [])
        if posts:
            storage.bulk_upsert_posts(posts)
            logger.info("main.posts_saved", count=len(posts))

    return result


async def run_comments_mode(
    browser: BrowserManager, storage: MongoStorage | None, url: str, depth: int
) -> list[dict]:
    """Exécute le scraping des commentaires d'un post."""
    scraper = CommentScraper(browser)
    comments = await scraper.scrape_comments(url, max_depth=depth)

    if storage and comments:
        storage.bulk_upsert_comments(comments)
        logger.info("main.comments_saved", count=len(comments))

    return comments


async def run_group_mode(
    browser: BrowserManager, storage: MongoStorage | None, url: str, limit: int
) -> dict:
    """Exécute le scraping d'un groupe Facebook."""
    scraper = GroupScraper(browser)
    result = await scraper.scrape_group(url, post_limit=limit)

    if storage and result.get("content"):
        group_doc = {k: v for k, v in result.items() if k != "posts"}
        storage.upsert_group(group_doc)

        posts = result.get("posts", [])
        if posts:
            storage.bulk_upsert_posts(posts)
            logger.info("main.posts_saved", count=len(posts))

    return result


async def run_batch_mode(
    browser: BrowserManager,
    storage: MongoStorage | None,
    filepath: str,
    batch_type: str,
    limit: int,
    resume: bool,
) -> dict:
    """Exécute le scraping par lot depuis un fichier d'URLs."""
    runner = BatchRunner(browser, storage)
    report = await runner.run_from_file(
        filepath=filepath,
        mode=batch_type,
        limit=limit,
        resume=resume,
    )
    return report


async def main() -> None:
    """Point d'entrée principal."""
    args = parse_args()
    setup_logging(args.log_level)

    logger.info(
        "main.start",
        mode=args.mode,
        url=args.url,
        file=args.file,
        limit=args.limit,
        depth=args.depth,
        proxy=bool(args.proxy),
    )

    # Initialiser les proxies
    proxies = []
    if args.proxy_list:
        proxies = load_proxy_list(args.proxy_list)
    elif args.proxy:
        proxies = [args.proxy]
    proxy_manager = ProxyManager(proxies)

    # Initialiser la session
    session_manager = SessionManager()

    # Initialiser MongoDB
    storage = None
    if not args.no_mongo:
        try:
            storage = MongoStorage()
            storage.connect()
        except Exception as e:
            logger.error("main.mongo_connection_failed", error=str(e))
            logger.warning("main.continuing_without_mongo")
            storage = None

    # Lancer le scraping
    async with BrowserManager(
        proxy_manager=proxy_manager,
        session_manager=session_manager,
        cookies_file=args.cookies,
    ) as browser:
        try:
            if args.mode == "page":
                result = await run_page_mode(browser, storage, args.url, args.limit)
            elif args.mode == "comments":
                result = await run_comments_mode(browser, storage, args.url, args.depth)
            elif args.mode == "group":
                result = await run_group_mode(browser, storage, args.url, args.limit)
            elif args.mode == "batch":
                result = await run_batch_mode(
                    browser,
                    storage,
                    args.file,
                    args.batch_type,
                    args.limit,
                    resume=not args.no_resume,
                )
            else:
                logger.error("main.unknown_mode", mode=args.mode)
                sys.exit(1)

            # Output JSON si pas de MongoDB
            if args.no_mongo or not storage:
                import json
                print(json.dumps(result, indent=2, ensure_ascii=False, default=str))

            logger.info("main.complete", mode=args.mode)

        except KeyboardInterrupt:
            logger.info("main.interrupted")
        except Exception as e:
            logger.error("main.fatal_error", error=str(e), mode=args.mode)
            sys.exit(1)
        finally:
            if storage:
                storage.close()


if __name__ == "__main__":
    asyncio.run(main())
