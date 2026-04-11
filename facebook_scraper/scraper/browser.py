"""Gestionnaire de navigateur Playwright avec anti-détection."""

import os
import shutil
import structlog
from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from fake_useragent import UserAgent

from config import (
    HEADLESS,
    DEFAULT_VIEWPORT,
    DEFAULT_LOCALE,
    DEFAULT_TIMEZONE,
    COOKIES_FILE,
)
from utils.proxy_manager import ProxyManager
from utils.session_manager import SessionManager
from utils.helpers import random_delay, simulate_mouse_movement

logger = structlog.get_logger(__name__)


class BrowserManager:
    """Context manager async pour gérer le cycle de vie du navigateur Playwright.

    Gère :
    - Lancement Chromium headless avec fingerprint réaliste
    - Rotation de proxy via ProxyManager
    - Restauration / sauvegarde de session via SessionManager
    - Injection de cookies Facebook
    - Anti-détection (webdriver, plugins, languages)
    """

    def __init__(
        self,
        proxy_manager: ProxyManager | None = None,
        session_manager: SessionManager | None = None,
        cookies_file: str | None = None,
    ):
        self._proxy_manager = proxy_manager or ProxyManager()
        self._session_manager = session_manager or SessionManager()
        self._cookies_file = cookies_file or COOKIES_FILE
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._ua = UserAgent(browsers=["chrome"], os=["windows", "macos", "linux"])

    async def __aenter__(self) -> "BrowserManager":
        await self.launch()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    async def launch(self) -> None:
        """Lance le navigateur avec les options anti-détection."""
        self._playwright = await async_playwright().start()

        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--disable-infobars",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-gpu",
            "--lang=fr-FR",
        ]

        proxy_config = self._proxy_manager.get_next() if self._proxy_manager.has_proxies else None

        browser_kwargs = {
            "headless": HEADLESS,
            "args": launch_args,
        }
        if proxy_config:
            browser_kwargs["proxy"] = proxy_config

        # Auto-detect Chromium executable if the default path doesn't work
        chromium_path = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
        if not chromium_path:
            # Check common pre-installed locations
            for candidate in [
                shutil.which("chromium-browser"),
                shutil.which("chromium"),
                shutil.which("google-chrome"),
            ]:
                if candidate:
                    chromium_path = candidate
                    break
            # Check playwright managed browsers
            if not chromium_path:
                pw_browsers = "/opt/pw-browsers"
                if os.path.isdir(pw_browsers):
                    for d in sorted(os.listdir(pw_browsers), reverse=True):
                        p = os.path.join(pw_browsers, d, "chrome-linux", "chrome")
                        if d.startswith("chromium-") and os.path.isfile(p):
                            chromium_path = p
                            break

        if chromium_path:
            browser_kwargs["executable_path"] = chromium_path

        self._browser = await self._playwright.chromium.launch(**browser_kwargs)
        logger.info(
            "browser.launched",
            headless=HEADLESS,
            proxy=bool(proxy_config),
        )

    async def new_context(self) -> BrowserContext:
        """Crée un nouveau contexte navigateur avec fingerprint réaliste."""
        user_agent = self._ua.random

        context_kwargs = {
            "user_agent": user_agent,
            "viewport": DEFAULT_VIEWPORT,
            "locale": DEFAULT_LOCALE,
            "timezone_id": DEFAULT_TIMEZONE,
            "color_scheme": "light",
            "java_script_enabled": True,
            "ignore_https_errors": True,
            "permissions": [],
        }

        # Restaurer la session existante si disponible
        state_path = self._session_manager.get_state_path("facebook.com")
        if state_path:
            context_kwargs["storage_state"] = state_path
            logger.info("browser.session_restored")

        self._context = await self._browser.new_context(**context_kwargs)

        # Injecter des scripts anti-détection avant chaque page
        await self._context.add_init_script("""
            // Masquer le flag webdriver
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});

            // Simuler des plugins réalistes
            Object.defineProperty(navigator, 'plugins', {
                get: () => [
                    {name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer'},
                    {name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai'},
                    {name: 'Native Client', filename: 'internal-nacl-plugin'}
                ]
            });

            // Simuler les langues
            Object.defineProperty(navigator, 'languages', {
                get: () => ['fr-FR', 'fr', 'en-US', 'en']
            });

            // Masquer l'automation Chrome
            window.chrome = {runtime: {}, loadTimes: function(){}, csi: function(){}};

            // Masquer les permissions Notification
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) =>
                parameters.name === 'notifications'
                    ? Promise.resolve({state: Notification.permission})
                    : originalQuery(parameters);
        """)

        # Charger les cookies Facebook si le fichier existe
        cookies = self._session_manager.load_cookies_from_file(self._cookies_file)
        if cookies:
            await self._context.add_cookies(cookies)
            logger.info("browser.cookies_injected", count=len(cookies))

        return self._context

    async def new_page(self, context: BrowserContext | None = None) -> Page:
        """Ouvre une nouvelle page dans le contexte donné ou celui par défaut."""
        ctx = context or self._context
        if not ctx:
            ctx = await self.new_context()

        page = await ctx.new_page()

        # Simuler un comportement humain initial
        await simulate_mouse_movement(page)

        return page

    async def navigate(self, page: Page, url: str, wait_until: str = "domcontentloaded") -> bool:
        """Navigation sécurisée avec gestion des timeouts."""
        try:
            await page.goto(url, wait_until=wait_until, timeout=30000)
            await random_delay(1.0, 2.0)
            logger.info("browser.navigated", url=url)
            return True
        except Exception as e:
            logger.error("browser.navigation_failed", url=url, error=str(e))
            return False

    async def save_session(self) -> None:
        """Sauvegarde l'état de session actuel."""
        if self._context:
            await self._session_manager.save_state(self._context, "facebook.com")

    async def close(self) -> None:
        """Ferme proprement le navigateur et sauvegarde la session."""
        try:
            if self._context:
                await self._session_manager.save_state(self._context, "facebook.com")
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
            logger.info("browser.closed")
        except Exception as e:
            logger.error("browser.close_error", error=str(e))
