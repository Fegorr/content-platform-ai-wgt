import os

# Must run before importing the app: tests never read .env.
os.environ["JWT_SECRET_KEY"] = "test-secret-key-at-least-32-characters-long"

import pytest

from src.auth.hashing import hash_password
from src.auth.jwt import create_access_token
from src.main import app
from src.models.content import ContentStatus
from src.utils.dependencies import get_content_repository, get_user_repository

TEST_USER_ID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
OTHER_USER_ID = "b2c3d4e5-f6a7-8901-bcde-f12345678901"
ADMIN_USER_ID = "c3d4e5f6-a7b8-9012-cdef-123456789012"


class FakeContentRepository:
    """In-memory stand-in with the same method names as ContentRepository."""

    def __init__(self):
        self._documents = {}

    def create(self, document: dict) -> str:
        """Store a copy of the document and return its id."""
        self._documents[document["id"]] = dict(document)
        return document["id"]

    def get_by_id(self, content_id: str) -> dict | None:
        """Return a copy of the stored document, or None if the id is unknown."""
        document = self._documents.get(content_id)
        return dict(document) if document is not None else None

    def list_visible(self, media_type: str, user_id: str) -> list[dict]:
        """Return published documents of this type plus this user's drafts of this type."""
        return [
            dict(document)
            for document in self._documents.values()
            if document["media_type"] == media_type
            and (
                document["status"] == ContentStatus.PUBLISHED.value
                or document["author_id"] == user_id
            )
        ]

    def list_all(self) -> list[dict]:
        """Return copies of every stored document."""
        return [dict(document) for document in self._documents.values()]

    def update(self, content_id: str, updates: dict) -> int:
        """Apply the updates and return 1, or 0 if the id is unknown."""
        if content_id not in self._documents:
            return 0
        self._documents[content_id].update(updates)
        return 1

    def delete(self, content_id: str) -> int:
        """Remove the document and return 1, or 0 if the id is unknown."""
        return 1 if self._documents.pop(content_id, None) is not None else 0


class FakeUserRepository:
    """In-memory stand-in with the same method names as UserRepository."""

    def __init__(self, users=None):
        self.users = {u["id"]: dict(u) for u in (users or [])}

    def create(self, document: dict) -> str:
        self.users[document["id"]] = dict(document)
        return document["id"]

    def get_by_id(self, user_id: str):
        user = self.users.get(user_id)
        return dict(user) if user else None

    def get_by_email(self, email: str):
        for user in self.users.values():
            if user["email"] == email:
                return dict(user)
        return None

    def update(self, user_id: str, updates: dict) -> int:
        if user_id not in self.users:
            return 0
        self.users[user_id].update(updates)
        return 1


def make_user(user_id, name, email, password, role="user"):
    return {
        "id": user_id,
        "name": name,
        "email": email,
        "hashed_password": hash_password(password),
        "role": role,
    }


def headers_for(user):
    return {"Authorization": f"Bearer {create_access_token(user['id'])}"}


# Hashed once per session: argon2 is slow and the autouse fixture runs for every test.
_TEST_USER = make_user(TEST_USER_ID, "Louise", "louise@test.com", "louise_pass_1")
_OTHER_USER = make_user(OTHER_USER_ID, "Sylvie", "sylvie@test.com", "sylvie_pass_1")
_ADMIN_USER = make_user(ADMIN_USER_ID, "Ada", "ada@test.com", "ada_pass_123", role="admin")


@pytest.fixture
def test_user():
    return dict(_TEST_USER)


@pytest.fixture
def other_user():
    return dict(_OTHER_USER)


@pytest.fixture
def admin_user():
    return dict(_ADMIN_USER)


@pytest.fixture(autouse=True)
def fake_user_repository(test_user, other_user, admin_user):
    """A fresh fake user repository per test, so tests never share data."""
    user_repo = FakeUserRepository([test_user, other_user, admin_user])
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    yield user_repo
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def fake_content_repository():
    """A fresh fake content repository per test, so tests never share data."""
    content_repo = FakeContentRepository()
    app.dependency_overrides[get_content_repository] = lambda: content_repo
    yield content_repo
    # Only remove our own override; fake_user_repository does the global clear().
    app.dependency_overrides.pop(get_content_repository, None)


@pytest.fixture
def auth_headers(test_user):
    return headers_for(test_user)


@pytest.fixture
def other_auth_headers(other_user):
    return headers_for(other_user)


@pytest.fixture
def admin_auth_headers(admin_user):
    return headers_for(admin_user)
