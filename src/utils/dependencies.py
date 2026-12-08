from fastapi import Depends

from src.db.content_repository import ContentRepository
from src.db.database import get_content_collection, get_users_collection
from src.db.user_repository import UserRepository
from src.services.auth_service import AuthService
from src.services.content_service import ContentService


def get_user_repository() -> UserRepository:
    """Return a user repository on the users collection."""
    return UserRepository(get_users_collection())


def get_auth_service(user_repository: UserRepository = Depends(get_user_repository)) -> AuthService:
    """Return an auth service that uses the given user repository."""
    return AuthService(user_repository)


def get_content_repository() -> ContentRepository:
    """Return a content repository on the content collection."""
    return ContentRepository(get_content_collection())


def get_content_service(
    content_repository: ContentRepository = Depends(get_content_repository),
) -> ContentService:
    """Return a content service that uses the given content repository."""
    return ContentService(content_repository)
