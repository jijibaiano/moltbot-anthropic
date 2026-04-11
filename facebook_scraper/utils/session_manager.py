"""Gestion des sessions et cookies persistants par domaine."""

import json
import os
import structlog
from pathlib import Path

logger = structlog.get_logger(__name__)


class SessionManager:
    """Gère la persistence des cookies et du storage state Playwright.

    Stocke les cookies par domaine dans un répertoire dédié pour
    permettre la reprise de session sans re-login.
    """

    def __init__(self, storage_dir: str = "/tmp/fb_scraper_sessions"):
        self._storage_dir = Path(storage_dir)
        self._storage_dir.mkdir(parents=True, exist_ok=True)
        logger.info("session_manager.init", storage_dir=str(self._storage_dir))

    def _get_state_path(self, domain: str) -> Path:
        """Chemin du fichier de state pour un domaine."""
        safe_domain = domain.replace("/", "_").replace(":", "_")
        return self._storage_dir / f"{safe_domain}_state.json"

    async def save_state(self, context, domain: str = "facebook.com") -> None:
        """Sauvegarde le storage state (cookies + localStorage) du contexte."""
        state_path = self._get_state_path(domain)
        try:
            state = await context.storage_state()
            with open(state_path, "w") as f:
                json.dump(state, f, indent=2)
            logger.info("session_manager.state_saved", domain=domain, path=str(state_path))
        except Exception as e:
            logger.error("session_manager.save_error", domain=domain, error=str(e))

    def get_state_path(self, domain: str = "facebook.com") -> str | None:
        """Retourne le chemin du state si le fichier existe."""
        state_path = self._get_state_path(domain)
        if state_path.exists():
            logger.info("session_manager.state_found", domain=domain)
            return str(state_path)
        return None

    def load_cookies_from_file(self, cookies_file: str) -> list[dict] | None:
        """Charge des cookies depuis un fichier JSON exporté.

        Le fichier doit contenir une liste de cookies au format Playwright :
        [{"name": "...", "value": "...", "domain": "...", "path": "/", ...}]
        ou au format Netscape/EditThisCookie.
        """
        if not os.path.exists(cookies_file):
            logger.warning("session_manager.cookies_file_not_found", path=cookies_file)
            return None

        try:
            with open(cookies_file, "r") as f:
                cookies = json.load(f)

            if not isinstance(cookies, list):
                logger.error("session_manager.invalid_cookies_format", path=cookies_file)
                return None

            # Normaliser au format Playwright si nécessaire
            normalized = []
            for cookie in cookies:
                entry = {
                    "name": cookie.get("name", ""),
                    "value": cookie.get("value", ""),
                    "domain": cookie.get("domain", ".facebook.com"),
                    "path": cookie.get("path", "/"),
                }
                if "expires" in cookie:
                    entry["expires"] = cookie["expires"]
                if "httpOnly" in cookie:
                    entry["httpOnly"] = cookie["httpOnly"]
                if "secure" in cookie:
                    entry["secure"] = cookie["secure"]
                if "sameSite" in cookie:
                    entry["sameSite"] = cookie["sameSite"]
                normalized.append(entry)

            logger.info(
                "session_manager.cookies_loaded",
                path=cookies_file,
                count=len(normalized),
            )
            return normalized

        except (json.JSONDecodeError, KeyError) as e:
            logger.error("session_manager.cookies_parse_error", error=str(e))
            return None

    def clear_session(self, domain: str = "facebook.com") -> None:
        """Supprime le fichier de state pour un domaine."""
        state_path = self._get_state_path(domain)
        if state_path.exists():
            state_path.unlink()
            logger.info("session_manager.state_cleared", domain=domain)
