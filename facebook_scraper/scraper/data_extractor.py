"""Extracteur de données embarquées dans le HTML Facebook.

Stratégie Apify #2 : Facebook embarque les données GraphQL dans des
balises <script> lors du chargement initial de la page. On parse ces
scripts pour extraire le JSON structuré sans avoir besoin d'intercepter
les requêtes réseau.

Patterns clés :
- require("RelayPrefetchedStreamCache").next("queryID", ...)
- __comet_infra_batch_response_wrapper__
- handleWithCustomApplyEach({...})
- requireLazy(["..."], function(module) { ... })
"""

import json
import re
import structlog
from typing import Any

logger = structlog.get_logger(__name__)


class EmbeddedDataExtractor:
    """Extrait les données Facebook embarquées dans les balises <script>.

    Parse le HTML initial pour trouver les payloads JSON contenant
    posts, commentaires et métadonnées de page/groupe.
    """

    # Patterns pour extraire le JSON des scripts Facebook
    SCRIPT_PATTERNS = [
        # Relay prefetch cache — format principal
        r'RelayPrefetchedStreamCache["\']?\)\.next\([^,]*,\s*(\{.+?\})\s*\)',
        # Batch response wrapper
        r'__comet_infra_batch_response_wrapper__\((\{.+?\})\)',
        # handleWithCustomApplyEach
        r'handleWithCustomApplyEach\((\{.+?\})\)',
        # data-sjs blobs (newer format)
        r'"result":\s*(\{"data":\{.+?\})\}',
    ]

    def __init__(self):
        self._extracted_data: list[dict] = []

    def extract_from_html(self, html: str) -> list[dict]:
        """Extrait toutes les données JSON des scripts du HTML.

        Args:
            html: Code HTML complet de la page.

        Returns:
            Liste de payloads JSON parsés.
        """
        self._extracted_data.clear()

        # Méthode 1 : Extraire les scripts data-sjs (format moderne Facebook)
        self._extract_data_sjs(html)

        # Méthode 2 : Extraire via patterns regex dans les scripts
        self._extract_via_patterns(html)

        # Méthode 3 : Extraire les gros blobs JSON bruts
        self._extract_json_blobs(html)

        logger.info(
            "data_extractor.complete",
            payloads_found=len(self._extracted_data),
        )
        return self._extracted_data

    def _extract_data_sjs(self, html: str) -> None:
        """Extrait les données des attributs data-sjs des scripts.

        Facebook moderne utilise :
        <script type="application/json" data-sjs>{"require":[["..."]]}
        """
        # Trouver les scripts avec data-sjs ou data-content-len
        pattern = r'<script[^>]*data-(?:sjs|content-len)[^>]*>(.*?)</script>'
        matches = re.findall(pattern, html, re.DOTALL)

        for match in matches:
            match = match.strip()
            if not match or not match.startswith("{"):
                continue
            try:
                data = json.loads(match)
                self._process_sjs_data(data)
            except json.JSONDecodeError:
                # Tenter un nettoyage
                try:
                    cleaned = self._clean_json_string(match)
                    data = json.loads(cleaned)
                    self._process_sjs_data(data)
                except (json.JSONDecodeError, ValueError):
                    continue

    def _process_sjs_data(self, data: dict) -> None:
        """Traite un payload data-sjs et extrait les données utiles."""
        if not isinstance(data, dict):
            return

        # Format {"require":[["RelayPrefetchedStreamCache","next",...,{"data":{...}}]]}
        requires = data.get("require", [])
        if isinstance(requires, list):
            for req in requires:
                if not isinstance(req, list) or len(req) < 4:
                    continue
                module_name = req[0] if req else ""
                if "Relay" in str(module_name) or "Stream" in str(module_name):
                    # Le payload est typiquement le dernier argument
                    for arg in reversed(req):
                        if isinstance(arg, dict) and ("data" in arg or "result" in arg):
                            self._extracted_data.append(arg)
                            break
                        if isinstance(arg, list):
                            for item in arg:
                                if isinstance(item, dict) and ("data" in item or "result" in item):
                                    self._extracted_data.append(item)

        # Format direct {"data": {...}}
        if "data" in data:
            self._extracted_data.append(data)

    def _extract_via_patterns(self, html: str) -> None:
        """Extraction via patterns regex classiques."""
        for pattern in self.SCRIPT_PATTERNS:
            try:
                matches = re.findall(pattern, html, re.DOTALL)
                for match in matches:
                    match = match.strip()
                    try:
                        data = json.loads(match)
                        if isinstance(data, dict):
                            self._extracted_data.append(data)
                    except json.JSONDecodeError:
                        continue
            except re.error:
                continue

    def _extract_json_blobs(self, html: str) -> None:
        """Extrait les gros objets JSON qui contiennent des données Facebook.

        Cherche les patterns {"data":{"node":... ou {"data":{"group":...
        """
        key_patterns = [
            r'(\{"data":\{"node":\{.+?\}\})',
            r'(\{"data":\{"group":\{.+?\}\})',
            r'(\{"data":\{"page":\{.+?\}\})',
            r'(\{"data":\{"viewer":\{.+?\}\})',
        ]

        for pattern in key_patterns:
            try:
                matches = re.findall(pattern, html, re.DOTALL)
                for match in matches[:5]:  # Limiter pour éviter les doublons
                    try:
                        # Essayer de parser, en fermant le JSON si tronqué
                        data = self._try_parse_json(match)
                        if data:
                            self._extracted_data.append(data)
                    except Exception:
                        continue
            except re.error:
                continue

    @staticmethod
    def _try_parse_json(text: str) -> dict | None:
        """Tente de parser du JSON, en corrigeant les troncatures courantes."""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Essayer de fermer les accolades/crochets ouverts
        open_braces = text.count("{") - text.count("}")
        open_brackets = text.count("[") - text.count("]")
        if open_braces > 0 or open_brackets > 0:
            text += "]" * max(0, open_brackets) + "}" * max(0, open_braces)
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass

        return None

    @staticmethod
    def _clean_json_string(text: str) -> str:
        """Nettoie une chaîne JSON potentiellement mal formée."""
        # Supprimer les caractères de contrôle
        text = re.sub(r'[\x00-\x1f\x7f]', '', text)
        # Corriger les échappements cassés
        text = text.replace("\\'", "'")
        return text

    def get_data(self) -> list[dict]:
        return list(self._extracted_data)

    def clear(self) -> None:
        self._extracted_data.clear()
