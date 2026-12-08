from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from src.main import app
from src.models.content import ImageFile, VideoFile
from src.services.content_service import ContentService
from src.utils.dependencies import get_content_service

client = TestClient(app)

FORBIDDEN_DETAIL = "You can only change your own content"


@pytest.fixture
def video_data():
    """Valid create payload. No id, author_id, media_type, created_at or status: the server sets those."""
    return {
        "title": "Test Video",
        "url": "https://example.com/test_video.mp4",
        "file_name": "test_video.mp4",
        "duration": 120,
        "resolution": "1920x1080",
        "frame_rate": 30.0,
    }


def seed_image(repository, author_id, status="published"):
    """Store an image document straight in the fake repository and return its id."""
    image = ImageFile(
        title="Test Image",
        author_id=UUID(author_id),
        url="https://example.com/test_image.jpeg",
        file_name="test_image.jpeg",
        resolution="1200x2050",
        status=status,
    )
    document = image.model_dump(mode="json")
    repository.create(document)
    return document["id"]


def create_video(video_data, headers):
    """POST a video and return its id."""
    return client.post("/videos", json=video_data, headers=headers).json()["id"]


def create_published_video(video_data, headers):
    """POST a video, publish it, and return its id."""
    video_id = create_video(video_data, headers)
    client.patch(f"/videos/{video_id}", json={"status": "published"}, headers=headers)
    return video_id


# ---------- POST ----------


def test_create_video(video_data, auth_headers, test_user):
    """Creating a valid video returns 201 with server-set fields."""
    response = client.post("/videos", json=video_data, headers=auth_headers)
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == video_data["title"]
    assert "id" in body
    assert "created_at" in body
    assert body["status"] == "draft"
    assert body["media_type"] == "video"
    assert body["author_id"] == test_user["id"]
    assert body["preview"] == "Duration: 120 seconds\nResolution: 1920x1080\nFrame rate: 30.0"
    assert body["can_edit"] is True
    assert body["can_delete"] is True
    assert "_id" not in body
    assert "hashed_password" not in body


def test_create_video_is_stored(video_data, auth_headers, fake_content_repository):
    """A created video is saved in the repository as a JSON-shaped document without preview."""
    video_id = create_video(video_data, auth_headers)
    stored = fake_content_repository.get_by_id(video_id)
    assert stored["media_type"] == "video"
    assert stored["status"] == "draft"
    assert "preview" not in stored
    assert "can_edit" not in stored


def test_create_video_ignores_server_fields(video_data, auth_headers, test_user):
    """media_type, author_id, status, id and created_at sent by the client are ignored."""
    video_data.update(
        {
            "media_type": "audio",
            "author_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
            "status": "published",
            "id": "client-chosen-id",
            "created_at": "2000-01-01T00:00:00Z",
        }
    )
    body = client.post("/videos", json=video_data, headers=auth_headers).json()
    assert body["media_type"] == "video"
    assert body["author_id"] == test_user["id"]
    assert body["status"] == "draft"
    assert body["id"] != "client-chosen-id"
    assert not body["created_at"].startswith("2000")


@pytest.mark.parametrize(
    "field", ["title", "url", "file_name", "duration", "resolution", "frame_rate"]
)
def test_create_video_missing_field(field, video_data, auth_headers):
    """Creating a video with one required field missing returns 422."""
    del video_data[field]
    response = client.post("/videos", json=video_data, headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("title", "   "),
        ("url", ""),
        ("file_name", ""),
        ("duration", 0),
        ("duration", -10),
        ("resolution", "1920-1080"),
        ("resolution", " 1920x1080 "),
        ("frame_rate", 0),
        ("frame_rate", -24.0),
    ],
)
def test_create_video_invalid_value(field, value, video_data, auth_headers):
    """Creating a video with one invalid value returns 422."""
    video_data[field] = value
    response = client.post("/videos", json=video_data, headers=auth_headers)
    assert response.status_code == 422


# ---------- GET one ----------


def test_get_video(video_data, auth_headers):
    """Getting an existing video returns 200 and its data."""
    video_id = create_video(video_data, auth_headers)
    response = client.get(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == video_id
    assert body["title"] == video_data["title"]
    assert body["duration"] == video_data["duration"]
    assert body["preview"] == "Duration: 120 seconds\nResolution: 1920x1080\nFrame rate: 30.0"
    assert "_id" not in body


def test_get_video_mine_can_edit_and_delete(video_data, auth_headers):
    """My own video has can_edit and can_delete true."""
    video_id = create_video(video_data, auth_headers)
    body = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert body["can_edit"] is True
    assert body["can_delete"] is True


def test_get_video_not_found(auth_headers):
    """Getting an unknown id returns 404 with 'Video not found'."""
    response = client.get("/videos/non-existent-id", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


@pytest.mark.parametrize("bad_id", ["12345", "not-a-uuid", "%20", "a" * 200])
def test_get_video_malformed_id(bad_id, auth_headers):
    """A malformed id returns 404, not 422."""
    response = client.get(f"/videos/{bad_id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


def test_get_video_wrong_type(auth_headers, test_user, fake_content_repository):
    """Getting an image's id from /videos returns 404."""
    image_id = seed_image(fake_content_repository, test_user["id"])
    response = client.get(f"/videos/{image_id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


# ---------- GET list ----------


def test_list_videos_only_videos(video_data, auth_headers, test_user, fake_content_repository):
    """Listing videos returns only videos, without Mongo's _id."""
    video_id = create_video(video_data, auth_headers)
    seed_image(fake_content_repository, test_user["id"])
    response = client.get("/videos", headers=auth_headers)
    assert response.status_code == 200
    items = response.json()
    assert [item["id"] for item in items] == [video_id]
    assert all(item["media_type"] == "video" for item in items)
    assert all("_id" not in item for item in items)
    assert all("preview" in item and "can_edit" in item and "can_delete" in item for item in items)


def test_list_videos_empty(auth_headers):
    """Listing videos when none exist returns an empty list."""
    response = client.get("/videos", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []


def test_list_videos_hides_other_users_drafts(video_data, other_auth_headers, auth_headers):
    """The list shows my drafts and others' published videos, not others' drafts."""
    my_draft = create_video(video_data, auth_headers)
    their_published = create_published_video(video_data, other_auth_headers)
    their_draft = create_video(video_data, other_auth_headers)
    ids = [item["id"] for item in client.get("/videos", headers=auth_headers).json()]
    assert my_draft in ids
    assert their_published in ids
    assert their_draft not in ids


def test_list_videos_admin_hides_other_users_drafts(video_data, other_auth_headers, admin_auth_headers):
    """An admin's list also leaves out other users' drafts."""
    their_published = create_published_video(video_data, other_auth_headers)
    their_draft = create_video(video_data, other_auth_headers)
    ids = [item["id"] for item in client.get("/videos", headers=admin_auth_headers).json()]
    assert their_published in ids
    assert their_draft not in ids


# ---------- PATCH ----------


def test_update_video(video_data, auth_headers):
    """Updating a title returns 200 and keeps the other fields."""
    video_id = create_video(video_data, auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"title": "New Title"}, headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"message": "Video updated"}
    item = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert item["title"] == "New Title"
    assert item["url"] == video_data["url"]
    assert item["duration"] == video_data["duration"]
    assert item["resolution"] == video_data["resolution"]
    assert item["status"] == "draft"


def test_update_video_refreshes_preview(video_data, auth_headers):
    """After changing the duration, the preview shows the new duration."""
    video_id = create_video(video_data, auth_headers)
    client.patch(f"/videos/{video_id}", json={"duration": 90}, headers=auth_headers)
    item = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert item["preview"] == "Duration: 90 seconds\nResolution: 1920x1080\nFrame rate: 30.0"


def test_update_video_preview_not_stored(video_data, auth_headers, fake_content_repository):
    """Updating a video does not save preview, can_edit or can_delete."""
    video_id = create_video(video_data, auth_headers)
    client.patch(f"/videos/{video_id}", json={"duration": 90}, headers=auth_headers)
    stored = fake_content_repository.get_by_id(video_id)
    assert stored["duration"] == 90
    assert "preview" not in stored
    assert "can_edit" not in stored
    assert "can_delete" not in stored


def test_update_video_ignores_server_fields(video_data, auth_headers, test_user):
    """Server-owned fields sent in a PATCH body are ignored."""
    video_id = create_video(video_data, auth_headers)
    body = {"title": "New", "author_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901", "media_type": "audio"}
    response = client.patch(f"/videos/{video_id}", json=body, headers=auth_headers)
    assert response.status_code == 200
    item = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert item["author_id"] == test_user["id"]
    assert item["media_type"] == "video"


def test_publish_video(video_data, auth_headers):
    """Setting status to published publishes the video."""
    video_id = create_video(video_data, auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"status": "published"}, headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"message": "Video updated"}
    assert client.get(f"/videos/{video_id}", headers=auth_headers).json()["status"] == "published"


def test_unpublish_video(video_data, auth_headers):
    """Setting status back to draft unpublishes the video."""
    video_id = create_published_video(video_data, auth_headers)
    client.patch(f"/videos/{video_id}", json={"status": "draft"}, headers=auth_headers)
    assert client.get(f"/videos/{video_id}", headers=auth_headers).json()["status"] == "draft"


def test_update_video_not_found(auth_headers):
    """Updating an unknown id returns 404 with 'Video not found'."""
    response = client.patch("/videos/non-existent-id", json={"title": "X"}, headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


def test_update_video_malformed_id(auth_headers):
    """Updating a malformed id returns 404, not 422."""
    response = client.patch("/videos/12345", json={"title": "X"}, headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


@pytest.mark.parametrize(
    "field,value",
    [
        ("title", ""),
        ("duration", 0),
        ("duration", -5),
        ("resolution", "big"),
        ("frame_rate", 0),
        ("url", ""),
    ],
)
def test_update_video_invalid_value(field, value, video_data, auth_headers):
    """Updating one field to an invalid value returns 422 and changes nothing."""
    video_id = create_video(video_data, auth_headers)
    response = client.patch(f"/videos/{video_id}", json={field: value}, headers=auth_headers)
    assert response.status_code == 422
    item = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert item[field] == video_data[field]


def test_update_video_invalid_status(video_data, auth_headers):
    """Updating status to an unknown value returns 422."""
    video_id = create_video(video_data, auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"status": "random"}, headers=auth_headers)
    assert response.status_code == 422


def test_update_video_empty_body(video_data, auth_headers):
    """An empty PATCH body returns 200 with 'No changes made'."""
    video_id = create_video(video_data, auth_headers)
    response = client.patch(f"/videos/{video_id}", json={}, headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"message": "No changes made"}


@pytest.fixture
def service_raising_validation_error(fake_content_repository):
    """Override the service so update_content raises a ValidationError; yield the Mock recording calls."""

    def raise_validation_error(*args, **kwargs):
        VideoFile.model_validate({})

    update_content = Mock(side_effect=raise_validation_error)

    real_service = ContentService(fake_content_repository)

    class StubService:
        """A service whose update_content always fails validation; other methods use the real service."""

        def __getattr__(self, name):
            """Delegate every other method to the real service."""
            return getattr(real_service, name)

        def update_content(self, *args, **kwargs):
            """Record the call, then raise a ValidationError."""
            return update_content(*args, **kwargs)

    app.dependency_overrides[get_content_service] = lambda: StubService()
    yield update_content
    app.dependency_overrides.pop(get_content_service, None)


def test_update_video_validation_error_from_service(
    video_data, auth_headers, service_raising_validation_error
):
    """A ValidationError raised by the service becomes a 422 shaped like FastAPI's own."""
    video_id = create_video(video_data, auth_headers)
    update_content = service_raising_validation_error
    response = client.patch(f"/videos/{video_id}", json={"title": "New"}, headers=auth_headers)
    update_content.assert_called_once()
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, list) and detail
    assert {"loc", "msg", "type"} <= set(detail[0])


def test_update_video_validation_error_hides_input(
    video_data, auth_headers, service_raising_validation_error
):
    """The 422 for a service ValidationError does not echo any 'input' value."""
    video_id = create_video(video_data, auth_headers)
    update_content = service_raising_validation_error
    response = client.patch(f"/videos/{video_id}", json={"title": "New"}, headers=auth_headers)
    update_content.assert_called_once()
    assert response.status_code == 422
    assert all("input" not in error for error in response.json()["detail"])


# ---------- DELETE ----------


def test_delete_video(video_data, auth_headers):
    """Deleting a video returns 200 and it can't be fetched afterwards."""
    video_id = create_video(video_data, auth_headers)
    response = client.delete(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {"message": "Video deleted"}
    assert client.get(f"/videos/{video_id}", headers=auth_headers).status_code == 404


def test_delete_video_not_found(auth_headers):
    """Deleting an unknown id returns 404 with 'Video not found'."""
    response = client.delete("/videos/non-existent-id", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


def test_delete_video_malformed_id(auth_headers):
    """Deleting a malformed id returns 404, not 422."""
    response = client.delete("/videos/12345", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


def test_delete_video_wrong_type(auth_headers, test_user, fake_content_repository):
    """Deleting an image's id from /videos returns 404 and keeps the image."""
    image_id = seed_image(fake_content_repository, test_user["id"])
    response = client.delete(f"/videos/{image_id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"
    assert fake_content_repository.get_by_id(image_id) is not None


def test_update_video_wrong_type(auth_headers, test_user, fake_content_repository):
    """Updating an image's id from /videos returns 404 and keeps the image unchanged."""
    image_id = seed_image(fake_content_repository, test_user["id"])
    response = client.patch(f"/videos/{image_id}", json={"title": "X"}, headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"
    assert fake_content_repository.get_by_id(image_id)["title"] == "Test Image"


# ---------- Ownership and draft privacy ----------


def test_get_video_other_users_draft(video_data, other_auth_headers, auth_headers):
    """Another user's draft is hidden: 404."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.get(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"


def test_get_video_other_users_published(video_data, other_auth_headers, auth_headers):
    """Another user's published video can be read, with can_edit and can_delete false."""
    video_id = create_published_video(video_data, other_auth_headers)
    response = client.get(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["can_edit"] is False
    assert response.json()["can_delete"] is False


def test_update_video_other_users_published(video_data, other_auth_headers, auth_headers):
    """Changing another user's published video returns 403 and changes nothing."""
    video_id = create_published_video(video_data, other_auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"title": "Hacked"}, headers=auth_headers)
    assert response.status_code == 403
    assert response.json()["detail"] == FORBIDDEN_DETAIL
    item = client.get(f"/videos/{video_id}", headers=auth_headers).json()
    assert item["title"] == video_data["title"]


def test_update_video_other_users_draft(video_data, other_auth_headers, auth_headers, fake_content_repository):
    """Changing another user's draft returns 404 and leaves it unchanged."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"title": "X"}, headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"
    assert fake_content_repository.get_by_id(video_id)["title"] == video_data["title"]


def test_delete_video_other_users_published(video_data, other_auth_headers, auth_headers):
    """Deleting another user's published video returns 403 and it still exists."""
    video_id = create_published_video(video_data, other_auth_headers)
    response = client.delete(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 403
    assert response.json()["detail"] == FORBIDDEN_DETAIL
    assert client.get(f"/videos/{video_id}", headers=auth_headers).status_code == 200


def test_delete_video_other_users_draft(video_data, other_auth_headers, auth_headers, fake_content_repository):
    """Deleting another user's draft returns 404 and it still exists."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.delete(f"/videos/{video_id}", headers=auth_headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Video not found"
    assert fake_content_repository.get_by_id(video_id) is not None


# ---------- Admin ----------


def test_get_video_admin_reads_other_users_draft(video_data, other_auth_headers, admin_auth_headers):
    """An admin can read another user's draft: can_edit false, can_delete true."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.get(f"/videos/{video_id}", headers=admin_auth_headers)
    assert response.status_code == 200
    assert response.json()["can_edit"] is False
    assert response.json()["can_delete"] is True


def test_get_video_admin_reads_other_users_published(video_data, other_auth_headers, admin_auth_headers):
    """An admin reading another user's published video gets can_edit false, can_delete true."""
    video_id = create_published_video(video_data, other_auth_headers)
    body = client.get(f"/videos/{video_id}", headers=admin_auth_headers).json()
    assert body["can_edit"] is False
    assert body["can_delete"] is True


def test_update_video_admin_forbidden(video_data, other_auth_headers, admin_auth_headers):
    """An admin can't edit another user's video: 403, nothing changes."""
    video_id = create_published_video(video_data, other_auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"title": "Admin edit"}, headers=admin_auth_headers)
    assert response.status_code == 403
    item = client.get(f"/videos/{video_id}", headers=admin_auth_headers).json()
    assert item["title"] == video_data["title"]


def test_update_video_admin_forbidden_on_draft(video_data, other_auth_headers, admin_auth_headers):
    """An admin patching another user's draft gets 403 and nothing changes."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.patch(f"/videos/{video_id}", json={"title": "Admin edit"}, headers=admin_auth_headers)
    assert response.status_code == 403
    item = client.get(f"/videos/{video_id}", headers=other_auth_headers).json()
    assert item["title"] == video_data["title"]


def test_delete_video_admin_deletes_other_users_published(video_data, other_auth_headers, admin_auth_headers):
    """An admin can delete another user's published video."""
    video_id = create_published_video(video_data, other_auth_headers)
    response = client.delete(f"/videos/{video_id}", headers=admin_auth_headers)
    assert response.status_code == 200
    assert response.json() == {"message": "Video deleted"}
    assert client.get(f"/videos/{video_id}", headers=admin_auth_headers).status_code == 404


def test_delete_video_admin_deletes_other_users_draft(video_data, other_auth_headers, admin_auth_headers):
    """An admin can delete another user's draft."""
    video_id = create_video(video_data, other_auth_headers)
    response = client.delete(f"/videos/{video_id}", headers=admin_auth_headers)
    assert response.status_code == 200
    assert client.get(f"/videos/{video_id}", headers=other_auth_headers).status_code == 404


# ---------- Auth ----------

ROUTES = [
    ("POST", "/videos"),
    ("GET", "/videos"),
    ("GET", "/videos/some-id"),
    ("PATCH", "/videos/some-id"),
    ("DELETE", "/videos/some-id"),
]


@pytest.mark.parametrize("method,path", ROUTES)
def test_videos_without_token(method, path, video_data):
    """Every video route returns 401 with a Bearer challenge when there is no token."""
    response = client.request(method, path, json=video_data)
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("method,path", ROUTES)
def test_videos_with_invalid_token(method, path, video_data):
    """Every video route returns 401 with a Bearer challenge for a made-up token."""
    headers = {"Authorization": "Bearer not-a-real-token"}
    response = client.request(method, path, json=video_data, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"] == "Could not validate credentials"
    assert response.headers["WWW-Authenticate"] == "Bearer"


# ---------- /docs Authorize button ----------


def test_openapi_has_oauth2_password_flow():
    """The OpenAPI schema has an OAuth2 password flow with tokenUrl 'login', so /docs shows Authorize."""
    components = app.openapi().get("components")
    assert components is not None, "OpenAPI schema has no components"
    schemes = components.get("securitySchemes")
    assert schemes, "OpenAPI components has no securitySchemes"
    oauth2 = [s for s in schemes.values() if s.get("type") == "oauth2"]
    assert oauth2, "No oauth2 security scheme found"
    password_flows = [s["flows"]["password"] for s in oauth2 if "password" in s.get("flows", {})]
    assert password_flows, "No oauth2 scheme has a password flow"
    assert any(flow.get("tokenUrl") == "login" for flow in password_flows), (
        f"No password flow has tokenUrl 'login': {password_flows}"
    )
