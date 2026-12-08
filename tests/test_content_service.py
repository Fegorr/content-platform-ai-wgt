import copy
from unittest.mock import Mock, patch
from uuid import UUID

import pytest
from pydantic import ValidationError

from src.models.content import VideoFile
from src.models.registry import CONTENT_TYPES
from src.services.content_service import ChangeResult, ContentService

LOUISE = {"id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890", "role": "user"}
SYLVIE = {"id": "b2c3d4e5-f6a7-8901-bcde-f12345678901", "role": "user"}
ADA = {"id": "c3d4e5f6-a7b8-9012-cdef-123456789012", "role": "admin"}

COMPUTED_KEYS = {"preview", "can_edit", "can_delete"}


def make_video(author=None, **overrides):
    """Build a stored video dict (JSON form); the author defaults to Louise."""
    author = author or LOUISE
    fields = {
        "title": "Intro",
        "author_id": UUID(author["id"]),
        "url": "https://example.com/v.mp4",
        "file_name": "v.mp4",
        "duration": 72,
        "resolution": "1920x1080",
        "frame_rate": 30.0,
    }
    fields.update(overrides)
    return VideoFile(**fields).model_dump(mode="json")


def make_item(media_type, author=None, **overrides):
    """Build a stored dict (JSON form) for any of the four types; the author defaults to Louise."""
    author = author or LOUISE
    base = {
        "title": "Item",
        "author_id": UUID(author["id"]),
        "url": "https://example.com/f",
        "file_name": "f",
    }
    extra = {
        "video": {"duration": 72, "resolution": "1920x1080", "frame_rate": 30.0},
        "audio": {"duration": 90},
        "image": {"resolution": "800x600"},
        "document": {"body": "Hello world"},
    }[media_type]
    return CONTENT_TYPES[media_type](**{**base, **extra, **overrides}).model_dump(mode="json")


@pytest.fixture
def repository():
    """A Mock content repository."""
    return Mock()


@pytest.fixture
def service(repository):
    """A ContentService on the Mock repository."""
    return ContentService(repository)


# ---------- ChangeResult ----------


def test_get_change_result_values():
    """ChangeResult is a str Enum with lowercase values."""
    assert ChangeResult.NOT_FOUND == "not_found"
    assert ChangeResult.FORBIDDEN == "forbidden"
    assert ChangeResult.NO_CHANGES == "no_changes"
    assert ChangeResult.UPDATED == "updated"
    assert ChangeResult.DELETED == "deleted"
    assert isinstance(ChangeResult.UPDATED, str)


# ---------- preview strings ----------


@pytest.mark.parametrize(
    "media_type, preview",
    [
        ("video", "Duration: 72 seconds\nResolution: 1920x1080\nFrame rate: 30.0"),
        ("audio", "Duration: 90 seconds"),
        ("image", "Resolution: 800x600"),
        ("document", "Hello world"),
    ],
)
def test_get_content_preview_for_each_type(service, repository, media_type, preview):
    """get_content adds the exact preview string for each of the four types."""
    stored = make_item(media_type)
    repository.get_by_id.return_value = stored
    result = service.get_content(media_type, stored["id"], LOUISE)
    assert result["preview"] == preview
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_document_preview_is_first_100_characters(service, repository):
    """A long document body is cut to 100 characters in the preview."""
    stored = make_item("document", body="x" * 150)
    repository.get_by_id.return_value = stored
    assert service.get_content("document", stored["id"], LOUISE)["preview"] == "x" * 100
    repository.get_by_id.assert_called_once_with(stored["id"])


# ---------- can_edit / can_delete ----------


@pytest.mark.parametrize(
    "user, can_edit, can_delete",
    [(LOUISE, True, True), (SYLVIE, False, False), (ADA, False, True)],
)
def test_get_content_can_edit_and_can_delete(service, repository, user, can_edit, can_delete):
    """can_edit is only for the author; can_delete for the author or an admin."""
    stored = make_video(LOUISE, status="published")
    repository.get_by_id.return_value = stored
    result = service.get_content("video", stored["id"], user)
    assert result["can_edit"] is can_edit
    assert result["can_delete"] is can_delete
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_does_not_change_repository_dict(service, repository):
    """The dict returned by the repository is not mutated."""
    stored = make_video()
    snapshot = copy.deepcopy(stored)
    repository.get_by_id.return_value = stored
    result = service.get_content("video", stored["id"], LOUISE)
    assert stored == snapshot
    assert result is not stored
    assert COMPUTED_KEYS <= set(result)
    repository.get_by_id.assert_called_once_with(stored["id"])


# ---------- create_content ----------


def test_create_content_saves_dump_and_adds_computed_keys(service, repository):
    """create_content saves exactly model_dump(mode='json') and returns it with the computed keys."""
    video = VideoFile(**{k: v for k, v in make_video().items() if k not in ("id", "created_at")}, id=UUID(int=1))
    repository.create.return_value = str(video.id)
    result = service.create_content(video, LOUISE)
    repository.create.assert_called_once_with(video.model_dump(mode="json"))
    assert result == {
        **video.model_dump(mode="json"),
        "preview": "Duration: 72 seconds\nResolution: 1920x1080\nFrame rate: 30.0",
        "can_edit": True,
        "can_delete": True,
    }


def test_create_content_does_not_save_computed_keys(service, repository):
    """preview, can_edit and can_delete never reach repository.create."""
    video = VideoFile(**make_video())
    result = service.create_content(video, LOUISE)
    repository.create.assert_called_once_with(video.model_dump(mode="json"))
    saved = repository.create.call_args.args[0]
    assert COMPUTED_KEYS.isdisjoint(saved)
    assert COMPUTED_KEYS <= set(result)


# ---------- list_content ----------


@pytest.mark.parametrize("user", [LOUISE, SYLVIE, ADA])
def test_list_content_queries_visible_items(service, repository, user):
    """list_content asks the repository for visible items of this type, admins included."""
    repository.list_visible.return_value = []
    assert service.list_content("video", user) == []
    repository.list_visible.assert_called_once_with("video", user["id"])


def test_list_content_returns_items_in_order_with_computed_keys(service, repository):
    """list_content returns every item in order, each with preview, can_edit and can_delete."""
    mine = make_video(LOUISE, title="Mine", status="published")
    theirs = make_video(SYLVIE, title="Theirs", status="published")
    snapshot = copy.deepcopy([mine, theirs])
    repository.list_visible.return_value = [mine, theirs]
    result = service.list_content("video", LOUISE)
    assert [item["title"] for item in result] == ["Mine", "Theirs"]
    assert [(i["can_edit"], i["can_delete"]) for i in result] == [(True, True), (False, False)]
    assert [item["preview"] for item in result] == [
        "Duration: 72 seconds\nResolution: 1920x1080\nFrame rate: 30.0"
    ] * 2
    assert [mine, theirs] == snapshot
    repository.list_visible.assert_called_once_with("video", LOUISE["id"])


def test_list_content_empty(service, repository):
    """list_content returns [] when there are no items."""
    repository.list_visible.return_value = []
    assert service.list_content("video", LOUISE) == []
    repository.list_visible.assert_called_once_with("video", LOUISE["id"])


# ---------- list_all_content ----------


def test_list_all_content_returns_every_item_with_computed_keys(service, repository):
    """list_all_content returns items of every type with preview, can_edit and can_delete."""
    items = [make_item("video", SYLVIE), make_item("document", LOUISE, status="published")]
    repository.list_all.return_value = items
    result = service.list_all_content(ADA)
    repository.list_all.assert_called_once_with()
    assert [i["media_type"] for i in result] == ["video", "document"]
    assert [i["preview"] for i in result] == [
        "Duration: 72 seconds\nResolution: 1920x1080\nFrame rate: 30.0",
        "Hello world",
    ]
    assert [(i["can_edit"], i["can_delete"]) for i in result] == [(False, True), (False, True)]


def test_list_all_content_does_not_change_repository_dicts(service, repository):
    """list_all_content leaves the dicts returned by the repository untouched."""
    items = [make_item("video", SYLVIE), make_item("document", LOUISE, status="published")]
    snapshot = copy.deepcopy(items)
    repository.list_all.return_value = items
    result = service.list_all_content(ADA)
    assert items == snapshot
    assert all(COMPUTED_KEYS <= set(item) for item in result)
    assert all(item is not stored for item, stored in zip(result, items))


def test_list_all_content_empty(service, repository):
    """list_all_content returns [] when nothing is stored."""
    repository.list_all.return_value = []
    assert service.list_all_content(ADA) == []
    repository.list_all.assert_called_once_with()


# ---------- get_content ----------


def test_get_content_unknown_id(service, repository):
    """get_content returns None for an unknown id."""
    repository.get_by_id.return_value = None
    assert service.get_content("video", "nope", LOUISE) is None
    repository.get_by_id.assert_called_once_with("nope")


def test_get_content_wrong_media_type(service, repository):
    """get_content returns None when the item has another media_type."""
    stored = make_item("audio", status="published")
    repository.get_by_id.return_value = stored
    assert service.get_content("video", stored["id"], LOUISE) is None
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_other_users_draft(service, repository):
    """get_content returns None for another user's draft."""
    stored = make_video(SYLVIE)
    repository.get_by_id.return_value = stored
    assert service.get_content("video", stored["id"], LOUISE) is None
    repository.get_by_id.assert_called_once_with(stored["id"])


@pytest.mark.parametrize("status", ["draft", "published"])
def test_get_content_own_item(service, repository, status):
    """get_content returns the user's own item, draft or published."""
    stored = make_video(LOUISE, status=status)
    repository.get_by_id.return_value = stored
    result = service.get_content("video", stored["id"], LOUISE)
    assert result["id"] == stored["id"]
    assert result["can_edit"] is True
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_other_users_published(service, repository):
    """get_content returns another user's published item."""
    stored = make_video(SYLVIE, status="published")
    repository.get_by_id.return_value = stored
    assert service.get_content("video", stored["id"], LOUISE)["id"] == stored["id"]
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_admin_reads_other_users_draft(service, repository):
    """An admin can read another user's draft."""
    stored = make_video(SYLVIE)
    repository.get_by_id.return_value = stored
    result = service.get_content("video", stored["id"], ADA)
    assert result["id"] == stored["id"]
    assert (result["can_edit"], result["can_delete"]) == (False, True)
    repository.get_by_id.assert_called_once_with(stored["id"])


def test_get_content_admin_wrong_media_type(service, repository):
    """Even an admin gets None when the media_type does not match."""
    stored = make_item("audio")
    repository.get_by_id.return_value = stored
    assert service.get_content("video", stored["id"], ADA) is None
    repository.get_by_id.assert_called_once_with(stored["id"])


# ---------- update_content: visibility and permission ----------


def test_update_content_unknown_id(service, repository):
    """Updating an unknown id gives NOT_FOUND and saves nothing."""
    repository.get_by_id.return_value = None
    assert service.update_content("video", "nope", {"title": "New"}, LOUISE) == ChangeResult.NOT_FOUND
    repository.update.assert_not_called()


def test_update_content_wrong_media_type(service, repository):
    """Updating an item through another media_type gives NOT_FOUND."""
    stored = make_item("audio")
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {"title": "New"}, LOUISE) == ChangeResult.NOT_FOUND
    repository.update.assert_not_called()


def test_update_content_other_users_draft(service, repository):
    """Updating another user's draft gives NOT_FOUND for a normal user."""
    stored = make_video(SYLVIE)
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {"title": "New"}, LOUISE) == ChangeResult.NOT_FOUND
    repository.update.assert_not_called()


def test_update_content_other_users_published(service, repository):
    """Updating another user's published item gives FORBIDDEN."""
    stored = make_video(SYLVIE, status="published")
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {"title": "New"}, LOUISE) == ChangeResult.FORBIDDEN
    repository.update.assert_not_called()


@pytest.mark.parametrize("status", ["draft", "published"])
def test_update_content_admin_is_forbidden(service, repository, status):
    """An admin editing another user's draft or published item gets FORBIDDEN."""
    stored = make_video(SYLVIE, status=status)
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {"title": "New"}, ADA) == ChangeResult.FORBIDDEN
    repository.update.assert_not_called()


def test_update_content_forbidden_wins_over_no_changes(service, repository):
    """The ownership check comes before the empty-changes check."""
    stored = make_video(SYLVIE, status="published")
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {}, LOUISE) == ChangeResult.FORBIDDEN
    repository.update.assert_not_called()


def test_update_content_forbidden_wins_over_invalid_value(service, repository):
    """The ownership check comes before validation, so no ValidationError for a non-author."""
    stored = make_video(SYLVIE, status="published")
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], {"duration": -5}, LOUISE) == ChangeResult.FORBIDDEN
    repository.update.assert_not_called()


# ---------- update_content: NO_CHANGES and ignored keys ----------


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"title": None},
        {"author_id": "x"},
        {"id": "x"},
        {"created_at": "2020-01-01T00:00:00Z"},
        {"media_type": "audio"},
        {"foo": 1},
        {"body": "not a video field"},
        {"title": None, "foo": 1, "author_id": "x"},
    ],
)
def test_update_content_no_changes(service, repository, changes):
    """Empty, None-only, server-only and unknown-only changes give NO_CHANGES and save nothing."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    assert service.update_content("video", stored["id"], changes, LOUISE) == ChangeResult.NO_CHANGES
    repository.update.assert_not_called()


def test_update_content_saves_only_client_editable_keys(service, repository):
    """Server fields and unknown keys are dropped even when a valid field is also sent."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    changes = {"title": "New", "author_id": "x", "foo": 1}
    assert service.update_content("video", stored["id"], changes, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


def test_update_content_never_saves_server_fields(service, repository):
    """id, author_id, created_at and media_type in changes are never saved."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    changes = {
        "title": "New",
        "id": "other-id",
        "author_id": SYLVIE["id"],
        "created_at": "2020-01-01T00:00:00Z",
        "media_type": "audio",
    }
    assert service.update_content("video", stored["id"], changes, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


def test_update_content_ignores_field_of_another_type(service, repository):
    """A key that belongs to another type (body on a video) is ignored."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    result = service.update_content("video", stored["id"], {"duration": 80, "body": "text"}, LOUISE)
    assert result == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"duration": 80})


def test_update_content_drops_none_values(service, repository):
    """Keys whose value is None are not saved."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    result = service.update_content("video", stored["id"], {"title": "New", "url": None}, LOUISE)
    assert result == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


# ---------- update_content: validation and saving ----------


def test_update_content_saves_validated_value(service, repository):
    """The saved title is the validated (stripped) value."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    result = service.update_content("video", stored["id"], {"title": "  New  "}, LOUISE)
    assert result == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


def test_update_content_multiple_fields(service, repository):
    """Only the changed keys are saved, several at once."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    result = service.update_content(
        "video", stored["id"], {"duration": 100, "resolution": "1280x720"}, LOUISE
    )
    assert result == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"duration": 100, "resolution": "1280x720"})


@pytest.mark.parametrize(
    "media_type, changes",
    [
        ("video", {"frame_rate": 60.0}),
        ("audio", {"duration": 120}),
        ("image", {"resolution": "100x100"}),
        ("document", {"body": "New body"}),
    ],
)
def test_update_content_type_specific_field(service, repository, media_type, changes):
    """Each type can change its own fields."""
    stored = make_item(media_type)
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    assert service.update_content(media_type, stored["id"], changes, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"duration": 0},
        {"duration": -1},
        {"resolution": "big"},
        {"title": "   "},
        {"frame_rate": float("nan")},
        {"status": "random"},
    ],
)
def test_update_content_invalid_value_raises(service, repository, changes):
    """An invalid merged item raises ValidationError and saves nothing."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    with pytest.raises(ValidationError):
        service.update_content("video", stored["id"], changes, LOUISE)
    repository.update.assert_not_called()


def test_update_content_does_not_change_repository_dict(service, repository):
    """update_content leaves the dict returned by the repository untouched."""
    stored = make_video()
    snapshot = copy.deepcopy(stored)
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    result = service.update_content("video", stored["id"], {"title": "New"}, LOUISE)
    assert result == ChangeResult.UPDATED
    assert stored == snapshot


def test_update_content_never_saves_computed_keys(service, repository):
    """preview, can_edit and can_delete in changes never reach repository.update."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    changes = {"title": "New", "preview": "x", "can_edit": False, "can_delete": False}
    assert service.update_content("video", stored["id"], changes, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


def test_update_content_own_draft_by_author(service, repository):
    """The author can update their own draft."""
    stored = make_video(LOUISE)
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    assert service.update_content("video", stored["id"], {"title": "New"}, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


# ---------- update_content: status ----------


def test_update_content_status_published_calls_publish(service, repository):
    """status published calls publish() and saves status as 'published'."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    original = VideoFile.publish
    with patch.object(VideoFile, "publish", autospec=True, side_effect=original) as publish:
        result = service.update_content("video", stored["id"], {"status": "published"}, LOUISE)
    assert result == ChangeResult.UPDATED
    publish.assert_called_once()
    repository.update.assert_called_once_with(stored["id"], {"status": "published"})


def test_update_content_status_draft_calls_unpublish(service, repository):
    """status draft calls unpublish() and saves status as 'draft'."""
    stored = make_video(status="published")
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    original = VideoFile.unpublish
    with patch.object(VideoFile, "unpublish", autospec=True, side_effect=original) as unpublish:
        result = service.update_content("video", stored["id"], {"status": "draft"}, LOUISE)
    assert result == ChangeResult.UPDATED
    unpublish.assert_called_once()
    repository.update.assert_called_once_with(stored["id"], {"status": "draft"})


def test_update_content_without_status_does_not_publish_or_unpublish(service, repository):
    """A change without status calls neither publish() nor unpublish()."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    with patch.object(VideoFile, "publish", autospec=True) as publish, patch.object(
        VideoFile, "unpublish", autospec=True
    ) as unpublish:
        result = service.update_content("video", stored["id"], {"title": "New"}, LOUISE)
    assert result == ChangeResult.UPDATED
    publish.assert_not_called()
    unpublish.assert_not_called()
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


def test_update_content_status_and_title_together(service, repository):
    """Status and another field are saved together."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 1
    changes = {"status": "published", "title": "New"}
    assert service.update_content("video", stored["id"], changes, LOUISE) == ChangeResult.UPDATED
    repository.update.assert_called_once_with(stored["id"], {"status": "published", "title": "New"})


# ---------- update_content: deleted meanwhile ----------


def test_update_content_deleted_meanwhile(service, repository):
    """repository.update returning 0 gives NOT_FOUND."""
    stored = make_video()
    repository.get_by_id.return_value = stored
    repository.update.return_value = 0
    assert service.update_content("video", stored["id"], {"title": "New"}, LOUISE) == ChangeResult.NOT_FOUND
    repository.update.assert_called_once_with(stored["id"], {"title": "New"})


# ---------- delete_content ----------


def test_delete_content_unknown_id(service, repository):
    """Deleting an unknown id gives NOT_FOUND and deletes nothing."""
    repository.get_by_id.return_value = None
    assert service.delete_content("video", "nope", LOUISE) == ChangeResult.NOT_FOUND
    repository.delete.assert_not_called()


def test_delete_content_wrong_media_type(service, repository):
    """Deleting through another media_type gives NOT_FOUND."""
    stored = make_item("audio")
    repository.get_by_id.return_value = stored
    assert service.delete_content("video", stored["id"], LOUISE) == ChangeResult.NOT_FOUND
    repository.delete.assert_not_called()


def test_delete_content_other_users_draft(service, repository):
    """A normal user deleting another user's draft gets NOT_FOUND."""
    stored = make_video(SYLVIE)
    repository.get_by_id.return_value = stored
    assert service.delete_content("video", stored["id"], LOUISE) == ChangeResult.NOT_FOUND
    repository.delete.assert_not_called()


def test_delete_content_other_users_published(service, repository):
    """A normal user deleting another user's published item gets FORBIDDEN."""
    stored = make_video(SYLVIE, status="published")
    repository.get_by_id.return_value = stored
    assert service.delete_content("video", stored["id"], LOUISE) == ChangeResult.FORBIDDEN
    repository.delete.assert_not_called()


@pytest.mark.parametrize("status", ["draft", "published"])
def test_delete_content_by_author(service, repository, status):
    """The author can delete their own draft or published item."""
    stored = make_video(LOUISE, status=status)
    repository.get_by_id.return_value = stored
    repository.delete.return_value = 1
    assert service.delete_content("video", stored["id"], LOUISE) == ChangeResult.DELETED
    repository.delete.assert_called_once_with(stored["id"])


@pytest.mark.parametrize("status", ["draft", "published"])
def test_delete_content_by_admin(service, repository, status):
    """An admin can delete another user's published item and draft."""
    stored = make_video(SYLVIE, status=status)
    repository.get_by_id.return_value = stored
    repository.delete.return_value = 1
    assert service.delete_content("video", stored["id"], ADA) == ChangeResult.DELETED
    repository.delete.assert_called_once_with(stored["id"])


def test_delete_content_admin_wrong_media_type(service, repository):
    """An admin deleting through another media_type still gets NOT_FOUND."""
    stored = make_item("audio")
    repository.get_by_id.return_value = stored
    assert service.delete_content("video", stored["id"], ADA) == ChangeResult.NOT_FOUND
    repository.delete.assert_not_called()


def test_delete_content_deleted_meanwhile(service, repository):
    """repository.delete returning 0 gives NOT_FOUND."""
    stored = make_video(LOUISE)
    repository.get_by_id.return_value = stored
    repository.delete.return_value = 0
    assert service.delete_content("video", stored["id"], LOUISE) == ChangeResult.NOT_FOUND
    repository.delete.assert_called_once_with(stored["id"])
