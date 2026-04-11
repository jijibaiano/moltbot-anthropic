"""Intercepteur de réponses GraphQL Facebook.

Stratégie Apify #1 : Facebook charge toutes ses données via des appels
GraphQL internes à /api/graphql/. En interceptant ces réponses réseau,
on obtient du JSON structuré au lieu de parser le DOM.

Endpoints clés :
- GroupsCometFeedRegularStoriesPaginationQuery → posts de groupe
- CometModernPageFeedPaginationQuery → posts de page
- UFI2CommentsProvider_commentsConnection → commentaires
"""

import json
import re
import structlog
from typing import Any

logger = structlog.get_logger(__name__)


class GraphQLInterceptor:
    """Intercepte et parse les réponses GraphQL de Facebook.

    Utilisation :
        interceptor = GraphQLInterceptor()
        await interceptor.attach(page)
        # ... naviguer et scroller ...
        posts = interceptor.get_posts()
        comments = interceptor.get_comments()
        page_info = interceptor.get_page_info()
    """

    # Noms de requêtes GraphQL connues pour chaque type de données
    POST_QUERIES = [
        "GroupsCometFeedRegularStoriesPaginationQuery",
        "GroupsCometFeedRegularStoriesQuery",
        "CometModernPageFeedPaginationQuery",
        "ProfileCometTimelineFeedPaginationQuery",
        "CometFeedStoryDefaultPaginationQuery",
        "GroupCometFeedRegularStoriesPaginationQuery__",
        "CometUFICommentsProviderForStoryQuery",
    ]

    COMMENT_QUERIES = [
        "UFI2CommentsProvider_commentsConnection",
        "CometUFICommentsPaginationQuery",
        "CommentsListComponentsPaginationQuery",
        "UFI2RepliesProvider_repliesConnection",
        "CometUFICommentsProviderQuery",
    ]

    PAGE_QUERIES = [
        "CometSinglePageContentContainerQuery",
        "PageCometTimelineListingRootQuery",
        "PagesCometAboutContainerQuery",
        "ProfileCometHeaderQuery",
        "CometModernPageFeedRootQuery",
    ]

    GROUP_QUERIES = [
        "GroupsCometFeedRegularStoriesQuery",
        "GroupCometHeaderQuery",
        "GroupCometAboutContainerQuery",
        "GroupsCometAboutContainerQuery",
    ]

    def __init__(self):
        self._posts_data: list[dict] = []
        self._comments_data: list[dict] = []
        self._page_info: dict = {}
        self._group_info: dict = {}
        self._raw_responses: list[dict] = []

    async def attach(self, page) -> None:
        """Attache l'intercepteur aux événements réseau de la page."""
        page.on("response", self._handle_response)
        logger.info("graphql_interceptor.attached")

    async def _handle_response(self, response) -> None:
        """Callback pour chaque réponse réseau."""
        url = response.url
        if "/api/graphql" not in url and "graphql" not in url:
            return

        try:
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type and "text" not in content_type:
                return

            body = await response.text()
            self._parse_graphql_response(body)

        except Exception as e:
            logger.debug("graphql_interceptor.response_error", error=str(e))

    def _parse_graphql_response(self, body: str) -> None:
        """Parse une réponse GraphQL (peut contenir plusieurs JSON)."""
        # Facebook envoie parfois du JSON concaténé ligne par ligne
        for line in body.split("\n"):
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                data = json.loads(line)
                self._raw_responses.append(data)
                self._extract_from_response(data)
            except json.JSONDecodeError:
                continue

    def _extract_from_response(self, data: dict) -> None:
        """Extrait les données utiles d'une réponse GraphQL parsée.

        Détecte le type de données par :
        1. Nom de requête GraphQL dans la réponse
        2. Structure des données (présence de clés connues)
        """
        data_str = json.dumps(data)

        # --- Détection par nom de requête ---
        for query_name in self.POST_QUERIES:
            if query_name in data_str:
                self._extract_posts(data)
                break

        for query_name in self.COMMENT_QUERIES:
            if query_name in data_str:
                self._extract_comments(data)
                break

        for query_name in self.PAGE_QUERIES:
            if query_name in data_str:
                self._extract_page_metadata(data)
                break

        for query_name in self.GROUP_QUERIES:
            if query_name in data_str:
                self._extract_group_metadata(data)
                break

        # --- Détection par structure (fallback) ---
        # Toujours tenter l'extraction par structure pour les données embarquées
        # qui ne contiennent pas de nom de requête

        # Posts : présence de "edges" avec des noeuds contenant "message"
        if self._find_first_by_key(data, "edges"):
            self._extract_posts(data)

        # Commentaires : noeuds avec "body" et "author"
        if self._find_first_by_key(data, "body") and self._find_first_by_key(data, "author"):
            self._extract_comments(data)

        # Groupe : clé "group" avec "name" ou "member_count"
        group_node = self._find_first_by_key(data, "group")
        if isinstance(group_node, dict) and ("name" in group_node or "member_count" in group_node):
            self._extract_group_metadata(data)

        # Page : clé "page" avec "name" ou "followers_count"
        page_node = self._find_first_by_key(data, "page")
        if isinstance(page_node, dict) and ("name" in page_node or "followers_count" in page_node):
            self._extract_page_metadata(data)

    def _extract_posts(self, data: dict) -> None:
        """Extrait les posts depuis une réponse GraphQL."""
        stories = self._find_all_by_key(data, "edges") + \
                  self._find_all_by_key(data, "stories")

        for story_list in stories:
            if not isinstance(story_list, list):
                continue
            for edge in story_list:
                node = edge.get("node", edge) if isinstance(edge, dict) else None
                if not node or not isinstance(node, dict):
                    continue

                post = self._parse_story_node(node)
                if post and post.get("content"):
                    # Déduplication par contenu
                    existing = {p.get("content", "")[:100] for p in self._posts_data}
                    if post["content"][:100] not in existing:
                        self._posts_data.append(post)
                        logger.debug(
                            "graphql_interceptor.post_found",
                            preview=post["content"][:60],
                        )

    def _parse_story_node(self, node: dict) -> dict | None:
        """Parse un noeud story/post GraphQL."""
        content = ""
        author_name = ""
        author_url = ""
        post_url = ""
        timestamp = ""
        likes = 0
        comments = 0
        shares = 0
        image_url = ""

        # Texte du post — chercher dans message, story, text
        message = self._find_first_by_key(node, "message")
        if isinstance(message, dict):
            content = message.get("text", "")
        if not content:
            text_obj = self._find_first_by_key(node, "text")
            if isinstance(text_obj, dict):
                content = text_obj.get("text", "")
            elif isinstance(text_obj, str):
                content = text_obj

        if not content:
            return None

        # Auteur
        actors = self._find_first_by_key(node, "actors")
        if isinstance(actors, list) and actors:
            actor = actors[0]
            author_name = actor.get("name", "")
            author_url = actor.get("url", actor.get("uri", ""))
        else:
            comet_sections = self._find_first_by_key(node, "comet_sections")
            if isinstance(comet_sections, dict):
                context = comet_sections.get("context_layout", {})
                story = context.get("story", {}) if isinstance(context, dict) else {}
                actors2 = story.get("actors", []) if isinstance(story, dict) else []
                if actors2:
                    author_name = actors2[0].get("name", "")
                    author_url = actors2[0].get("url", "")

        # URL du post
        post_url = node.get("url", node.get("uri", ""))
        if not post_url:
            wwwURL = self._find_first_by_key(node, "wwwURL")
            if isinstance(wwwURL, str):
                post_url = wwwURL

        # Timestamp
        creation_time = node.get("creation_time", None)
        if not creation_time:
            creation_time = self._find_first_by_key(node, "creation_time")
        if isinstance(creation_time, (int, float)):
            from datetime import datetime, timezone
            timestamp = datetime.fromtimestamp(creation_time, tz=timezone.utc).isoformat()

        # Engagement — feedback
        feedback = self._find_first_by_key(node, "feedback")
        if isinstance(feedback, dict):
            # Réactions
            reaction_count = self._find_first_by_key(feedback, "reaction_count")
            if isinstance(reaction_count, dict):
                likes = reaction_count.get("count", 0)
            elif isinstance(reaction_count, (int, float)):
                likes = int(reaction_count)

            # Commentaires
            comment_count = self._find_first_by_key(feedback, "comment_count")
            if isinstance(comment_count, dict):
                comments = comment_count.get("total_count", 0)
            elif isinstance(comment_count, (int, float)):
                comments = int(comment_count)

            # Partages
            share_count = self._find_first_by_key(feedback, "share_count")
            if isinstance(share_count, dict):
                shares = share_count.get("count", 0)
            elif isinstance(share_count, (int, float)):
                shares = int(share_count)

            # Fallback top_level_comments
            if comments == 0:
                top_comments = self._find_first_by_key(feedback, "top_level_comments")
                if isinstance(top_comments, dict):
                    comments = top_comments.get("count", 0)

        # Image
        attachments = self._find_first_by_key(node, "attachments")
        if isinstance(attachments, list):
            for att in attachments:
                if isinstance(att, dict):
                    media = self._find_first_by_key(att, "media")
                    if isinstance(media, dict):
                        img = media.get("image", media.get("photo", {}))
                        if isinstance(img, dict):
                            image_url = img.get("uri", img.get("url", ""))
                            break

        return {
            "content": content,
            "author_name": author_name,
            "author_url": author_url,
            "post_url": post_url,
            "timestamp": timestamp,
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "image_url": image_url,
        }

    def _extract_comments(self, data: dict) -> None:
        """Extrait les commentaires depuis une réponse GraphQL."""
        # Chercher les noeuds commentaire
        comment_edges = self._find_all_by_key(data, "edges")

        for edge_list in comment_edges:
            if not isinstance(edge_list, list):
                continue
            for edge in edge_list:
                node = edge.get("node", edge) if isinstance(edge, dict) else None
                if not node or not isinstance(node, dict):
                    continue

                # Vérifier que c'est un commentaire (a un body.text)
                body = node.get("body", {})
                if not isinstance(body, dict) or "text" not in body:
                    # Essayer preferred_body
                    body = node.get("preferred_body", {})
                    if not isinstance(body, dict) or "text" not in body:
                        continue

                text = body.get("text", "")
                if not text:
                    continue

                author = node.get("author", {})
                author_name = author.get("name", "") if isinstance(author, dict) else ""
                author_url = author.get("url", "") if isinstance(author, dict) else ""

                created_time = node.get("created_time", 0)
                timestamp = ""
                if isinstance(created_time, (int, float)) and created_time > 0:
                    from datetime import datetime, timezone
                    timestamp = datetime.fromtimestamp(created_time, tz=timezone.utc).isoformat()

                likes = 0
                feedback = node.get("feedback", {})
                if isinstance(feedback, dict):
                    rc = self._find_first_by_key(feedback, "reaction_count")
                    if isinstance(rc, dict):
                        likes = rc.get("count", 0)
                    elif isinstance(rc, (int, float)):
                        likes = int(rc)

                comment_data = {
                    "content": text,
                    "author_name": author_name,
                    "author_url": author_url,
                    "timestamp": timestamp,
                    "likes": likes,
                    "comment_id": node.get("id", ""),
                    "parent_id": node.get("parent_comment_id", ""),
                }

                existing_ids = {c.get("comment_id") for c in self._comments_data if c.get("comment_id")}
                if comment_data["comment_id"] and comment_data["comment_id"] not in existing_ids:
                    self._comments_data.append(comment_data)

    def _extract_page_metadata(self, data: dict) -> None:
        """Extrait les métadonnées d'une page depuis GraphQL."""
        # Chercher le noeud Page
        page_node = self._find_first_by_key(data, "page")
        if not isinstance(page_node, dict):
            page_node = data

        name = self._find_first_by_key(page_node, "name")
        if isinstance(name, str) and name:
            self._page_info["name"] = name

        # Catégorie
        category = self._find_first_by_key(page_node, "category_name")
        if isinstance(category, str):
            self._page_info["category"] = category
        if not self._page_info.get("category"):
            cat_type = self._find_first_by_key(page_node, "category_type")
            if isinstance(cat_type, str):
                self._page_info["category"] = cat_type

        # Followers
        followers = self._find_first_by_key(page_node, "followers_count")
        if isinstance(followers, (int, float)):
            self._page_info["followers"] = int(followers)

        # Likes
        page_likes = self._find_first_by_key(page_node, "page_likers")
        if isinstance(page_likes, dict):
            self._page_info["likes"] = page_likes.get("count", 0)

        # Description
        about = self._find_first_by_key(page_node, "about")
        if isinstance(about, dict):
            self._page_info["description"] = about.get("text", "")
        elif isinstance(about, str):
            self._page_info["description"] = about

        # Website
        website = self._find_first_by_key(page_node, "website")
        if isinstance(website, str):
            self._page_info["website"] = website

        # Email
        emails = self._find_first_by_key(page_node, "emails")
        if isinstance(emails, list) and emails:
            self._page_info["email"] = emails[0]

    def _extract_group_metadata(self, data: dict) -> None:
        """Extrait les métadonnées d'un groupe depuis GraphQL."""
        group_node = self._find_first_by_key(data, "group")
        if not isinstance(group_node, dict):
            group_node = data

        name = self._find_first_by_key(group_node, "name")
        if isinstance(name, str) and name:
            self._group_info["name"] = name

        member_count = self._find_first_by_key(group_node, "member_count")
        if isinstance(member_count, (int, float)):
            self._group_info["members"] = int(member_count)
        # Fallback
        if not self._group_info.get("members"):
            group_members = self._find_first_by_key(group_node, "group_member_profiles")
            if isinstance(group_members, dict):
                self._group_info["members"] = group_members.get("count", 0)

        description = self._find_first_by_key(group_node, "description")
        if isinstance(description, dict):
            self._group_info["description"] = description.get("text", "")
        elif isinstance(description, str):
            self._group_info["description"] = description

        privacy = self._find_first_by_key(group_node, "group_privacy")
        if isinstance(privacy, str):
            self._group_info["privacy"] = privacy.lower()

    # --- Accesseurs ---

    def get_posts(self) -> list[dict]:
        return list(self._posts_data)

    def get_comments(self) -> list[dict]:
        return list(self._comments_data)

    def get_page_info(self) -> dict:
        return dict(self._page_info)

    def get_group_info(self) -> dict:
        return dict(self._group_info)

    def get_raw_responses(self) -> list[dict]:
        return list(self._raw_responses)

    def clear(self) -> None:
        self._posts_data.clear()
        self._comments_data.clear()
        self._page_info.clear()
        self._group_info.clear()
        self._raw_responses.clear()

    # --- Utilitaires de traversée JSON ---

    @staticmethod
    def _find_first_by_key(data: Any, key: str) -> Any:
        """Trouve la première valeur associée à une clé dans un JSON imbriqué."""
        if isinstance(data, dict):
            if key in data:
                return data[key]
            for v in data.values():
                result = GraphQLInterceptor._find_first_by_key(v, key)
                if result is not None:
                    return result
        elif isinstance(data, list):
            for item in data:
                result = GraphQLInterceptor._find_first_by_key(item, key)
                if result is not None:
                    return result
        return None

    @staticmethod
    def _find_all_by_key(data: Any, key: str, results: list | None = None) -> list:
        """Trouve toutes les valeurs associées à une clé dans un JSON imbriqué."""
        if results is None:
            results = []
        if isinstance(data, dict):
            if key in data:
                results.append(data[key])
            for v in data.values():
                GraphQLInterceptor._find_all_by_key(v, key, results)
        elif isinstance(data, list):
            for item in data:
                GraphQLInterceptor._find_all_by_key(item, key, results)
        return results
