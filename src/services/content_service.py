from enum import Enum

from src.models.content import BaseContent, ContentStatus
from src.models.registry import CONTENT_TYPES
from src.models.user import UserRole

# Fields the server sets: a client can never change them.
_SERVER_FIELDS = frozenset({"id", "author_id", "created_at", "media_type"})


def _is_admin(user: dict) -> bool:
    """Say whether the user's role is admin."""
    return user["role"] == UserRole.ADMIN


class ChangeResult(str, Enum):
    """The outcome of an update or delete, for the router to turn into a status code."""

    NOT_FOUND = "not_found"
    FORBIDDEN = "forbidden"
    NO_CHANGES = "no_changes"
    UPDATED = "updated"
    DELETED = "deleted"


class ContentService:
    """Business rules for content: visibility, ownership, PATCH merging and computed keys."""

    def __init__(self, repository):
        self._repository = repository

    def create_content(self, content: BaseContent, user: dict) -> dict:
        """Save a new content item and return it with preview, can_edit and can_delete."""
        document = content.model_dump(mode="json")
        self._repository.create(document)
        return self._add_computed_keys(document, user)

    def list_content(self, media_type: str, user: dict) -> list[dict]:
        """Return the items of one type that the user may see."""
        items = self._repository.list_visible(media_type, user["id"])
        return [self._add_computed_keys(item, user) for item in items]

    def list_all_content(self, user: dict) -> list[dict]:
        """Return every content item of every type (the admin route checks the role)."""
        return [self._add_computed_keys(item, user) for item in self._repository.list_all()]

    def get_content(self, media_type: str, content_id: str, user: dict) -> dict | None:
        """Return one item, or None when it is not visible to the user."""
        item = self._get_visible_item(media_type, content_id, user)
        if item is None:
            return None
        return self._add_computed_keys(item, user)

    def update_content(
        self, media_type: str, content_id: str, changes: dict, user: dict
    ) -> ChangeResult:
        """Apply the author's changes after re-validating the merged item."""
        item = self._get_visible_item(media_type, content_id, user)
        if item is None:
            return ChangeResult.NOT_FOUND
        if item["author_id"] != user["id"]:
            return ChangeResult.FORBIDDEN

        model_class = CONTENT_TYPES[item["media_type"]]
        editable_fields = set(model_class.model_fields) - _SERVER_FIELDS
        editable_changes = {
            key: value
            for key, value in changes.items()
            if key in editable_fields and value is not None
        }
        if not editable_changes:
            return ChangeResult.NO_CHANGES

        content = model_class(**{**item, **editable_changes})
        if "status" in editable_changes:
            if content.status == ContentStatus.PUBLISHED:
                content.publish()
            else:
                content.unpublish()

        validated = content.model_dump(mode="json")
        updates = {key: validated[key] for key in editable_changes}
        if self._repository.update(content_id, updates) == 0:
            return ChangeResult.NOT_FOUND
        return ChangeResult.UPDATED

    def delete_content(self, media_type: str, content_id: str, user: dict) -> ChangeResult:
        """Delete an item if the user is its author or an admin."""
        item = self._get_visible_item(media_type, content_id, user)
        if item is None:
            return ChangeResult.NOT_FOUND
        if not self._can_delete(item, user):
            return ChangeResult.FORBIDDEN
        if self._repository.delete(content_id) == 0:
            return ChangeResult.NOT_FOUND
        return ChangeResult.DELETED

    def _get_visible_item(self, media_type: str, content_id: str, user: dict) -> dict | None:
        """Return the stored item if it has this type and the user may see it."""
        item = self._repository.get_by_id(content_id)
        if item is None or item["media_type"] != media_type:
            return None
        is_visible = (
            item["status"] == ContentStatus.PUBLISHED
            or item["author_id"] == user["id"]
            or _is_admin(user)
        )
        return item if is_visible else None

    @staticmethod
    def _can_delete(item: dict, user: dict) -> bool:
        """Say whether the user is the item's author or an admin."""
        return item["author_id"] == user["id"] or _is_admin(user)

    def _add_computed_keys(self, item: dict, user: dict) -> dict:
        """Return a copy of the item with preview, can_edit and can_delete added."""
        preview = CONTENT_TYPES[item["media_type"]](**item).get_preview()
        return {
            **item,
            "preview": preview,
            "can_edit": item["author_id"] == user["id"],
            "can_delete": self._can_delete(item, user),
        }
