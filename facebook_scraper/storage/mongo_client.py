"""Client MongoDB pour le stockage des données scrapées."""

import structlog
from pymongo import MongoClient, ASCENDING
from pymongo.errors import ConnectionFailure, DuplicateKeyError

from config import MONGO_URI, MONGO_DB

logger = structlog.get_logger(__name__)


class MongoStorage:
    """Client MongoDB avec upsert et indexation automatique.

    Collections :
        - pages : métadonnées de pages Facebook
        - posts : posts scrapés (pages + groupes)
        - comments : commentaires et réponses
        - groups : métadonnées de groupes
    """

    def __init__(self, uri: str = MONGO_URI, db_name: str = MONGO_DB):
        self._uri = uri
        self._db_name = db_name
        self._client: MongoClient | None = None
        self._db = None

    def connect(self) -> None:
        """Établit la connexion à MongoDB et crée les index."""
        try:
            self._client = MongoClient(self._uri, serverSelectionTimeoutMS=5000)
            # Vérifier la connexion
            self._client.admin.command("ping")
            self._db = self._client[self._db_name]
            self._ensure_indexes()
            logger.info("mongo.connected", db=self._db_name)
        except ConnectionFailure as e:
            logger.error("mongo.connection_failed", error=str(e))
            raise

    def _ensure_indexes(self) -> None:
        """Crée les index nécessaires pour les performances."""
        # Index unique sur l'URL pour éviter les doublons
        self._db["pages"].create_index([("url", ASCENDING)], unique=True)
        self._db["posts"].create_index([("url", ASCENDING)], unique=True)
        self._db["comments"].create_index([("url", ASCENDING)], unique=True)
        self._db["groups"].create_index([("url", ASCENDING)], unique=True)

        # Index composites pour les requêtes fréquentes
        self._db["posts"].create_index([("metadata.page_name", ASCENDING), ("scraped_at", ASCENDING)])
        self._db["posts"].create_index([("metadata.group_name", ASCENDING), ("scraped_at", ASCENDING)])
        self._db["comments"].create_index([("metadata.post_url", ASCENDING), ("scraped_at", ASCENDING)])

        logger.info("mongo.indexes_created")

    def upsert_page(self, data: dict) -> str:
        """Insère ou met à jour une page Facebook."""
        return self._upsert("pages", data)

    def upsert_post(self, data: dict) -> str:
        """Insère ou met à jour un post."""
        return self._upsert("posts", data)

    def upsert_comment(self, data: dict) -> str:
        """Insère ou met à jour un commentaire."""
        return self._upsert("comments", data)

    def upsert_group(self, data: dict) -> str:
        """Insère ou met à jour un groupe."""
        return self._upsert("groups", data)

    def bulk_upsert_posts(self, posts: list[dict]) -> int:
        """Upsert en lot pour les posts."""
        return self._bulk_upsert("posts", posts)

    def bulk_upsert_comments(self, comments: list[dict]) -> int:
        """Upsert en lot pour les commentaires."""
        return self._bulk_upsert("comments", comments)

    def _upsert(self, collection: str, data: dict) -> str:
        """Upsert générique basé sur l'URL."""
        try:
            result = self._db[collection].update_one(
                {"url": data["url"]},
                {"$set": data},
                upsert=True,
            )
            doc_id = str(result.upserted_id or data["url"])
            logger.debug("mongo.upsert", collection=collection, url=data.get("url"))
            return doc_id
        except DuplicateKeyError:
            logger.debug("mongo.duplicate_skipped", collection=collection, url=data.get("url"))
            return data.get("url", "")
        except Exception as e:
            logger.error("mongo.upsert_error", collection=collection, error=str(e))
            raise

    def _bulk_upsert(self, collection: str, documents: list[dict]) -> int:
        """Upsert en lot avec gestion des erreurs individuelles."""
        if not documents:
            return 0

        from pymongo import UpdateOne

        operations = [
            UpdateOne(
                {"url": doc["url"]},
                {"$set": doc},
                upsert=True,
            )
            for doc in documents
            if doc.get("url")
        ]

        if not operations:
            return 0

        try:
            result = self._db[collection].bulk_write(operations, ordered=False)
            total = result.upserted_count + result.modified_count
            logger.info(
                "mongo.bulk_upsert",
                collection=collection,
                upserted=result.upserted_count,
                modified=result.modified_count,
            )
            return total
        except Exception as e:
            logger.error("mongo.bulk_upsert_error", collection=collection, error=str(e))
            raise

    def close(self) -> None:
        """Ferme la connexion MongoDB."""
        if self._client:
            self._client.close()
            logger.info("mongo.disconnected")
