"""Gestion des proxies résidentiels rotatifs."""

import random
import structlog
from urllib.parse import urlparse

logger = structlog.get_logger(__name__)


class ProxyManager:
    """Gère la rotation de proxies résidentiels.

    Accepte une liste de proxies au format http://user:pass@host:port
    ou un proxy unique. Rotation round-robin avec fallback aléatoire.
    """

    def __init__(self, proxies: list[str] | str | None = None):
        if proxies is None:
            self._proxies = []
        elif isinstance(proxies, str):
            self._proxies = [proxies] if proxies else []
        else:
            self._proxies = [p for p in proxies if p]
        self._index = 0
        logger.info("proxy_manager.init", proxy_count=len(self._proxies))

    @property
    def has_proxies(self) -> bool:
        return len(self._proxies) > 0

    def get_next(self) -> dict | None:
        """Retourne le prochain proxy en rotation au format Playwright."""
        if not self._proxies:
            return None

        proxy_url = self._proxies[self._index % len(self._proxies)]
        self._index += 1

        return self._parse_proxy(proxy_url)

    def get_random(self) -> dict | None:
        """Retourne un proxy aléatoire au format Playwright."""
        if not self._proxies:
            return None
        return self._parse_proxy(random.choice(self._proxies))

    def mark_failed(self, proxy_url: str) -> None:
        """Marque un proxy comme échoué et le retire de la rotation."""
        self._proxies = [p for p in self._proxies if p != proxy_url]
        logger.warning(
            "proxy_manager.proxy_removed",
            proxy=self._mask_proxy(proxy_url),
            remaining=len(self._proxies),
        )

    def _parse_proxy(self, proxy_url: str) -> dict:
        """Convertit une URL proxy en dict Playwright."""
        parsed = urlparse(proxy_url)
        proxy_config = {"server": f"{parsed.scheme}://{parsed.hostname}:{parsed.port}"}
        if parsed.username:
            proxy_config["username"] = parsed.username
        if parsed.password:
            proxy_config["password"] = parsed.password

        logger.debug(
            "proxy_manager.selected", proxy=self._mask_proxy(proxy_url)
        )
        return proxy_config

    @staticmethod
    def _mask_proxy(proxy_url: str) -> str:
        """Masque les identifiants dans l'URL proxy pour les logs."""
        parsed = urlparse(proxy_url)
        if parsed.username:
            return f"{parsed.scheme}://***:***@{parsed.hostname}:{parsed.port}"
        return proxy_url
