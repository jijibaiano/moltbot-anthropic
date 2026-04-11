"""Runner de scraping par lot pour traiter une liste d'URLs de groupes/pages."""

import asyncio
import json
import structlog
from pathlib import Path

from scraper.browser import BrowserManager
from scraper.group_scraper import GroupScraper
from scraper.page_scraper import PageScraper
from storage.mongo_client import MongoStorage
from utils.helpers import random_delay, now_iso

logger = structlog.get_logger(__name__)


class BatchRunner:
    """Exécute le scraping sur une liste d'URLs avec gestion d'erreurs par URL.

    Caractéristiques :
    - Traitement séquentiel avec délai aléatoire entre chaque groupe
    - Skip automatique en cas de captcha ou erreur
    - Rapport final avec succès/échecs/skips
    - Sauvegarde progressive en MongoDB (pas de perte si crash)
    - Fichier de progression pour reprendre après interruption
    """

    def __init__(
        self,
        browser_manager: BrowserManager,
        storage: MongoStorage | None = None,
    ):
        self._browser = browser_manager
        self._storage = storage
        self._group_scraper = GroupScraper(browser_manager)
        self._page_scraper = PageScraper(browser_manager)

    async def run_from_file(
        self,
        filepath: str,
        mode: str = "group",
        limit: int = 50,
        resume: bool = True,
    ) -> dict:
        """Lance le scraping par lot depuis un fichier d'URLs.

        Args:
            filepath: Chemin vers le fichier d'URLs (une par ligne).
            mode: "group" ou "page".
            limit: Nombre de posts par groupe/page.
            resume: Reprendre depuis la dernière URL traitée.

        Returns:
            Rapport final {total, success, failed, skipped, results}.
        """
        urls = self._load_urls(filepath)
        if not urls:
            logger.error("batch_runner.no_urls", filepath=filepath)
            return self._empty_report()

        # Charger la progression si resume activé
        progress_file = Path(filepath).with_suffix(".progress.json")
        completed_urls = set()
        if resume and progress_file.exists():
            try:
                with open(progress_file) as f:
                    progress = json.load(f)
                    completed_urls = set(progress.get("completed", []))
                logger.info(
                    "batch_runner.resuming",
                    already_done=len(completed_urls),
                    remaining=len(urls) - len(completed_urls),
                )
            except Exception:
                pass

        # Filtrer les URLs déjà traitées
        pending_urls = [u for u in urls if u not in completed_urls]

        report = {
            "total": len(urls),
            "pending": len(pending_urls),
            "success": len(completed_urls),
            "failed": 0,
            "skipped": 0,
            "results": [],
            "errors": [],
            "started_at": now_iso(),
        }

        logger.info(
            "batch_runner.start",
            total=len(urls),
            pending=len(pending_urls),
            mode=mode,
            limit=limit,
        )

        for idx, url in enumerate(pending_urls, 1):
            logger.info(
                "batch_runner.processing",
                index=idx,
                total=len(pending_urls),
                url=url,
            )

            try:
                if mode == "group":
                    result = await self._group_scraper.scrape_group(
                        url, post_limit=limit, include_top_comments=False
                    )
                else:
                    result = await self._page_scraper.scrape_page(url, post_limit=limit)

                # Vérifier si c'est un résultat vide (captcha, etc.)
                error = result.get("raw", {}).get("error", "")
                if error:
                    report["skipped"] += 1
                    report["errors"].append({"url": url, "error": error})
                    logger.warning("batch_runner.skipped", url=url, reason=error)
                else:
                    # Sauvegarder en MongoDB
                    if self._storage:
                        self._save_result(result, mode)
                    report["success"] += 1
                    report["results"].append({
                        "url": url,
                        "name": result.get("content", ""),
                        "posts": len(result.get("posts", [])),
                    })
                    logger.info(
                        "batch_runner.success",
                        url=url,
                        name=result.get("content", ""),
                        posts=len(result.get("posts", [])),
                    )

            except Exception as e:
                report["failed"] += 1
                report["errors"].append({"url": url, "error": str(e)})
                logger.error("batch_runner.failed", url=url, error=str(e))

            # Marquer comme traité et sauvegarder la progression
            completed_urls.add(url)
            self._save_progress(progress_file, completed_urls)

            # Délai anti-détection entre chaque groupe (5-15s)
            if idx < len(pending_urls):
                await random_delay(5.0, 15.0)

        report["completed_at"] = now_iso()

        logger.info(
            "batch_runner.complete",
            total=report["total"],
            success=report["success"],
            failed=report["failed"],
            skipped=report["skipped"],
        )

        return report

    def _load_urls(self, filepath: str) -> list[str]:
        """Charge et déduplique les URLs depuis un fichier."""
        try:
            with open(filepath) as f:
                lines = f.readlines()

            urls = []
            seen = set()
            for line in lines:
                url = line.strip().rstrip("/")
                if url and not url.startswith("#") and url not in seen:
                    seen.add(url)
                    urls.append(url)

            logger.info("batch_runner.urls_loaded", count=len(urls), filepath=filepath)
            return urls
        except FileNotFoundError:
            logger.error("batch_runner.file_not_found", filepath=filepath)
            return []

    def _save_result(self, result: dict, mode: str) -> None:
        """Sauvegarde un résultat en MongoDB."""
        try:
            # Sauvegarder le document principal (sans les posts)
            doc = {k: v for k, v in result.items() if k != "posts"}
            if mode == "group":
                self._storage.upsert_group(doc)
            else:
                self._storage.upsert_page(doc)

            # Sauvegarder les posts séparément
            posts = result.get("posts", [])
            if posts:
                self._storage.bulk_upsert_posts(posts)
        except Exception as e:
            logger.error("batch_runner.save_error", error=str(e))

    def _save_progress(self, progress_file: Path, completed: set) -> None:
        """Sauvegarde le fichier de progression pour resume."""
        try:
            with open(progress_file, "w") as f:
                json.dump(
                    {"completed": list(completed), "updated_at": now_iso()},
                    f,
                    indent=2,
                )
        except Exception as e:
            logger.debug("batch_runner.progress_save_error", error=str(e))

    def _empty_report(self) -> dict:
        return {
            "total": 0,
            "pending": 0,
            "success": 0,
            "failed": 0,
            "skipped": 0,
            "results": [],
            "errors": [],
        }
