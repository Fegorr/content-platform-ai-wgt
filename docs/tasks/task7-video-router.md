# Task7: Video schemas and router

Branch: task7/video-router

## Description
Add the first content router: VideoCreate/VideoUpdate/VideoResponse, a shared
MessageResponse, and POST/GET/GET one/PATCH/DELETE on /videos, all behind
get_current_user. The router only turns payloads into domain models and ChangeResults
into status codes; ContentService (Task 6) holds the rules. Also adds the
FakeContentRepository to tests/conftest.py and checks that /docs now has the Authorize button.

## Input
- Built on task6/content-service (PR #10, not merged yet). Rebase onto main once it's merged.
- Already exists: src/services/content_service.py (ContentService, ChangeResult),
  src/utils/dependencies.py (get_content_repository, get_content_service, get_auth_service),
  src/auth/dependencies.py (oauth2_scheme, get_current_user), src/models/content.py
  (VideoFile, ContentStatus, MediaType), src/main.py (auth router only), tests/conftest.py
  (FakeUserRepository, users, header fixtures, autouse fake_user_repository).
- Does not exist yet: src/schemas/video.py, src/schemas/common.py, src/routers/videos.py,
  tests/test_videos.py, FakeContentRepository, /images and /logout.
- Source of truth: CLAUDE.md, docs/domain-spec.md ("Schemas", "API", "Content service"),
  testing-conventions ("Required tests for every endpoint"). If this brief and the domain
  spec disagree, the domain spec wins.

## Output
- src/schemas/common.py: MessageResponse                              ← implementer
- src/schemas/video.py: VideoCreate, VideoUpdate, VideoResponse       ← implementer
- src/routers/videos.py: the five /videos routes                     ← implementer
- src/main.py: include the video router                              ← implementer
- tests/conftest.py: FakeContentRepository + autouse fixture         ← test-writer
- tests/test_videos.py                                               ← test-writer
- tests/test_utils_dependencies.py: add src.routers.videos to IMPORT_CHECK ← test-writer
- docs/domain-spec.md, docs/roadmap.md: updated by the main session with this brief

## Roles involved
- test-writer: tests/conftest.py (FakeContentRepository), tests/test_videos.py,
  IMPORT_CHECK in tests/test_utils_dependencies.py
- test-runner: red check, then green check
- implementer: src/schemas/common.py, src/schemas/video.py, src/routers/videos.py,
  src/main.py. Never edits tests/.
- code-reviewer: reviews the diff

## Rules / behaviour
Every public function and class has a one-line docstring (python-conventions).

Schemas
1. MessageResponse(message: str) lives in src/schemas/common.py, shared by all content routers.
2. VideoCreate: title, url, file_name, duration, resolution, frame_rate with the same
   constraints as VideoFile (title stripped, min 1; url/file_name min 1; duration int > 0;
   resolution ^[0-9]+x[0-9]+$; frame_rate > 0, no inf/nan). Extra fields are ignored.
   No id, author_id, created_at, status or media_type.
3. VideoUpdate: the same fields, all optional with the same constraints, plus
   status: ContentStatus | None.
4. VideoResponse: every VideoFile field (id, title, author_id, created_at, status,
   media_type, url, file_name, duration, resolution, frame_rate) plus preview: str,
   can_edit: bool, can_delete: bool. Never _id. Schemas are flat and separate from the models.

Router (src/routers/videos.py)
5. APIRouter with dependencies=[Depends(get_current_user)]; current_user is a parameter
   where the service needs it; the service comes from Depends(get_content_service).
   Every route has response_model. Path id is `video_id: str` (unknown or malformed → 404,
   never 422). media_type passed to the service is MediaType.VIDEO.
6. POST /videos → 201 VideoResponse. The router builds VideoFile from the payload plus
   author_id = current_user["id"]; id, created_at, status (draft) and media_type come from
   the server. Client-sent media_type/author_id/status/id are ignored.
7. GET /videos → 200 list[VideoResponse]: everyone's published videos plus my own drafts
   (same for admins). Only videos.
8. GET /videos/{video_id} → 200 VideoResponse, or 404 "Video not found".
9. PATCH /videos/{video_id} → body VideoUpdate; the router passes
   payload.model_dump(exclude_unset=True) to update_content.
   UPDATED → 200 {"message": "Video updated"}; NO_CHANGES → 200 {"message": "No changes made"};
   NOT_FOUND → 404 "Video not found"; FORBIDDEN → 403 "You can only change your own content".
10. If update_content raises pydantic's ValidationError, the router catches it and returns
    422 with the error details ({"detail": [...]}, a list like FastAPI's own 422); nothing is saved.
11. DELETE /videos/{video_id}: DELETED → 200 {"message": "Video deleted"}; NOT_FOUND → 404
    "Video not found"; FORBIDDEN → 403 "You can only change your own content".
12. Responses never contain _id or hashed_password.

src/main.py
13. app.include_router(videos.router) next to the auth router.
14. app.openapi() has an OAuth2 password flow security scheme with tokenUrl "login"
    (the Authorize button). This rule was moved here from the roadmap's "Notes for later
    tasks" (the note was removed there); it started in Task 5.
15. Importing src.routers.videos (and src.main) with no MONGODB_URI does not call get_client.

tests/conftest.py
16. FakeContentRepository has exactly ContentRepository's method names (create, get_by_id,
    list_visible, list_all, update, delete), stores copies (dict(document)) and returns
    copies. list_visible applies the same rule as the real query: this media_type, and
    published or authored by this user. update/delete return 0 for an unknown id.
17. A new autouse fixture fake_content_repository puts a fresh FakeContentRepository into
    app.dependency_overrides[get_content_repository] per test and yields it. The existing
    fake_user_repository fixture stays as it is (tests/test_auth_dependencies.py uses it).
    No FakeTokenBlocklistRepository yet (Task 11). No Protocol (open decision 2).

Required tests (testing-conventions "Required tests for every endpoint")
18. Every row of the table for /videos, except "logged-out token" (Task 11): POST valid /
    server fields ignored / missing field / invalid value; GET one existing / unknown /
    other type / other's draft / other's published / mine can_edit+can_delete / other's
    published false+false / admin false+true; GET list only videos / empty / visibility;
    PATCH valid + follow-up GET / preview refresh / publish / unknown / invalid value /
    invalid status / empty body / other's published 403 unchanged / other's draft 404;
    DELETE existing / unknown / other's published 403 / other's draft 404; admin reads
    draft 200 / admin PATCH 403 unchanged / admin deletes published 200 / admin deletes
    draft 200; no token and invalid token → 401 with WWW-Authenticate: Bearer on all five routes.
19. A 422 test for rule 10 and the Authorize test for rule 14.

## Testing notes
- Follow tests/test_videos.py in .claude/skills/testing-conventions/examples.md, but:
  - /images doesn't exist yet: for "id of another content type", seed an image document
    (ImageFile(...).model_dump(mode="json")) straight into the fake_content_repository
    fixture, then GET /videos/{id} → 404. Same for the "only videos" list test.
  - No /logout yet: skip the logged-out-token parametrized test (see Out of scope).
  - The example conftest's get_token_blocklist_repository and fake_repositories don't exist:
    use rule 17 instead.
- Rule 10: override get_content_service with a stub whose update_content raises a real
  ValidationError (e.g. from VideoFile.model_validate({})); assert 422, "detail" is a list,
  and nothing was saved in the fake.
- Rule 14: assert on app.openapi()["components"]["securitySchemes"]: a type "oauth2" scheme
  whose flows.password.tokenUrl == "login".
- video_data fixture: a valid create payload; sad tests copy it and change one thing.

## Out of scope
- No image/audio/document schemas or routers (Task 8). No /admin/content, require_admin (Task 12).
- No logged-out-token tests, /logout or FakeTokenBlocklistRepository (Task 11; roadmap note added).
- No /register (Task 9). No file uploads (open decision 1): url only.
- No generic router factory (Part 3). No Protocol (open decision 2). No version pins (decision 3).
- Never read, create or edit .env.

## Acceptance criteria (check before asking Maria to review)
- [ ] All new tests were red first, then green
- [ ] Existing tests unchanged (except conftest additions and IMPORT_CHECK) and green
- [ ] Full suite passes: `pytest -q`
- [ ] code-reviewer: no blocking issues
- [ ] New packages: none expected
- [ ] No .env or secrets in the diff
- [ ] Manual check, optional until sign-up exists: `uvicorn src.main:app --env-file .env --reload`,
      /docs shows the Authorize button and /videos routes; Authorize with a real user works.
      If no user exists yet, this moves to Task 9's acceptance criteria (roadmap note).
- [ ] After PR #10 merges: `git pull origin main --rebase`, tests still pass
- [ ] This brief and the domain-spec/roadmap updates are committed on task7/video-router
- [ ] PR opened with `gh pr create --base main --fill`
