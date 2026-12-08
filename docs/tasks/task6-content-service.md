# Task6: ContentService and its wiring

Branch: task6/content-service

## Description
Add ContentService, which holds the content business rules: visibility (drafts are
private), ownership (only the author edits, the author or an admin deletes), PATCH merging
and re-validation, publish()/unpublish(), and the computed preview, can_edit and can_delete
keys on every returned item. Also add the collection -> repository -> service wiring for
content, so Task 7 only needs schemas and the video router.

## Input
- Already exists: src/models/content.py (BaseContent, VideoFile, ImageFile, AudioFile,
  DocumentFile, ContentStatus, MediaType), src/models/registry.py (CONTENT_TYPES),
  src/db/content_repository.py (ContentRepository: create, get_by_id, list_visible,
  list_all, update, delete), src/db/database.py (get_content_collection),
  src/utils/dependencies.py (get_user_repository, get_auth_service).
- Does not exist yet: src/services/content_service.py, tests/test_content_service.py,
  get_content_repository and get_content_service.
- Source of truth: CLAUDE.md "Who can do what" and "Architecture", and docs/domain-spec.md
  "Content service". If this brief and the domain spec disagree, the domain spec wins.

## Output
- src/services/content_service.py: ChangeResult, ContentService          ← implementer
- src/utils/dependencies.py: get_content_repository, get_content_service ← implementer
- src/models/registry.py: type annotation only (rule 24)                 ← implementer
- docs/domain-spec.md, docs/roadmap.md: updated by the main session with this brief
- tests/test_content_service.py                                          ← test-writer
- tests/test_utils_dependencies.py: content wiring tests (rules 21–23)   ← test-writer
- tests/test_models.py: docstring of test_get_registry_content_types (rule 25) ← test-writer

## Roles involved
- test-writer: writes tests/test_content_service.py and the content wiring tests in
  tests/test_utils_dependencies.py; updates the docstring of
  test_get_registry_content_types in tests/test_models.py (rule 25)
- test-runner: red check, then green check
- implementer: src/services/content_service.py, src/utils/dependencies.py, and the
  CONTENT_TYPES annotation in src/models/registry.py (rule 24). Never edits tests/.
- code-reviewer: reviews the diff, including the rule 24 annotation

## Rules / behaviour
Every public function and class has a one-line docstring (python-conventions).
`user` is always a dict with at least `id` (str) and `role` ("user" or "admin").

ChangeResult
1. ChangeResult is a str Enum in src/services/content_service.py:
   NOT_FOUND = "not_found", FORBIDDEN = "forbidden", NO_CHANGES = "no_changes",
   UPDATED = "updated", DELETED = "deleted".

Returned items (every method that returns content)
2. Each returned item is the stored dict plus `preview`: the stored dict turned back into
   its model with CONTENT_TYPES[media_type] and `get_preview()` called. Test the exact
   preview string for all four types.
3. Each returned item also has `can_edit` (author_id == user["id"]) and `can_delete`
   (author_id == user["id"] or user["role"] == "admin"). Test: author -> true/true;
   other user -> false/false; admin on another user's item -> false/true.
4. The service does not change the dict the repository returned (it builds a new one).
5. `preview`, `can_edit` and `can_delete` are never passed to repository.create or
   repository.update.

create_content(content: BaseContent, user: dict) -> dict
6. Calls repository.create once with exactly content.model_dump(mode="json").
7. Returns that dict with preview, can_edit (true) and can_delete (true) added.

list_content(media_type: str, user: dict) -> list[dict]
8. Calls repository.list_visible(media_type, user["id"]) once, for admins too.
9. Returns every item it got, in the same order, each with the rule 2–3 keys.
   No items -> [].

list_all_content(user: dict) -> list[dict]
10. Calls repository.list_all() once and returns every item with the rule 2–3 keys.
    No role check in the service: only the admin route (Task 12) calls it.

get_content(media_type: str, content_id: str, user: dict) -> dict | None
11. Calls repository.get_by_id(content_id). Returns None when the item doesn't exist,
    has another media_type, or is another user's draft and the user is not an admin.
12. Returns the item (with the rule 2–3 keys) when it is the user's own (draft or
    published), another user's published item, or any item when the user is an admin.

update_content(media_type: str, content_id: str, changes: dict, user: dict) -> ChangeResult
Checked in this order. For every result except UPDATED, repository.update is not called.
13. Not visible (unknown id, other media_type, another user's draft for a non-admin)
    -> NOT_FOUND.
14. Visible but author_id != user["id"] -> FORBIDDEN. Admins included: an admin on another
    user's published item or draft gets FORBIDDEN.
15. Client-editable fields are: title, url, file_name, the type's own fields (duration,
    resolution, frame_rate, body: whichever the model class has) and status. Keys whose
    value is None are dropped. id, author_id, created_at and media_type are never saved,
    and any other key in changes that is not a client-editable field of this type (e.g.
    "body" on a video, "foo") is ignored. Nothing left -> NO_CHANGES (e.g. {},
    {"title": None}, {"author_id": "x"}, {"foo": 1}). Test both: server fields are
    never saved, and unknown keys are ignored.
16. The stored item merged with only the kept keys from rule 15 (never the dropped ones,
    so e.g. an author_id in changes can't alter the item) is re-validated with
    CONTENT_TYPES[media_type]. If that fails, pydantic's ValidationError is raised (not
    caught) and nothing is saved.
17. status "published" -> publish() is called on the validated model; status "draft"
    -> unpublish(). Test with patch.object on the model class that the method was called.
18. repository.update is called once with content_id and only the changed keys, with
    their values from the validated model in JSON form (e.g. title "  New  " is saved as
    "New"; status as "published"). Only the client-editable keys from rule 15 that were
    in changes are in it: never id, author_id, created_at, media_type or an unknown key,
    even when changes also has a valid field (e.g. {"title": "New", "author_id": "x",
    "foo": 1} saves only {"title": "New"}).
19. repository.update returns 0 (the item was deleted meanwhile) -> NOT_FOUND;
    otherwise -> UPDATED.

delete_content(media_type: str, content_id: str, user: dict) -> ChangeResult
20. Not visible -> NOT_FOUND. Visible, not the author and not an admin -> FORBIDDEN.
    In both cases repository.delete is not called. Author or admin -> repository.delete
    (content_id) once -> DELETED, or NOT_FOUND if it returns 0. Test admin deleting
    another user's published item and another user's draft.

Wiring (src/utils/dependencies.py)
21. get_content_repository() returns ContentRepository(get_content_collection()). Test by
    patching src.utils.dependencies.get_content_collection: calls reach that collection.
22. get_content_service(content_repository = Depends(get_content_repository)) returns
    ContentService(content_repository). Test that the service uses the given repository.
23. Importing src.services.content_service and src.utils.dependencies with no MONGODB_URI
    set does not call get_client (add content_service to the existing import check).

Roadmap notes for Task 6 (all three from docs/roadmap.md "Notes for later tasks")
- ContentService must not call update() when there are no changes, and must only pass
  client-editable fields plus status (never id, author_id, created_at or media_type).
  Test both. Covered by rules 15 and 18.
24. Annotate CONTENT_TYPES as Mapping[MediaType, type[BaseContent]] (no new test; the
    reviewer checks it).
25. Update the docstring of test_get_registry_content_types in tests/test_models.py: the
    keys are MediaType members, not strings. Don't change its assertions.

## Testing notes
- tests/test_content_service.py uses Mock() repositories, never a fake class. The
  FakeContentRepository in tests/conftest.py comes with the video router in Task 7.
- Mock() checks follow testing-conventions "Services":
  check the return value AND the call; on NOT_FOUND/FORBIDDEN/NO_CHANGES paths check the
  write method with assert_not_called().
- Build stored dicts from real models with model_dump(mode="json"), so ids are strings,
  like the real repository returns them.
- User dicts use the ids and roles of test_user (Louise), other_user (Sylvie) and
  admin_user (Ada) from the testing-conventions table. These are plain dicts in the test
  file; the service never needs the user repository.
- Parametrize where the only difference is the user or the media type.

## Out of scope
- No schemas, no content routers, no change to src/main.py (Task 7).
- No FakeContentRepository in tests/conftest.py (Task 7, when the router needs it).
- No require_admin and no GET /admin/content (Task 12).
- No updated_at (Task 18), no pagination (Task 17).
- No Protocol for the repositories (open decision 2).
- Never read, create or edit .env.

## Acceptance criteria (check before asking Maria to review)
- [ ] All new tests were red first, then green
- [ ] Existing tests unchanged (except the rule 25 docstring) and green
- [ ] Full suite passes: `pytest -q`
- [ ] code-reviewer: no blocking issues
- [ ] New packages: none expected
- [ ] No .env or secrets in the diff
- [ ] `git pull origin main --rebase` done, tests still pass
- [ ] This brief, the domain-spec and roadmap updates are committed on task6/content-service
- [ ] PR opened with `gh pr create --base main --fill`
