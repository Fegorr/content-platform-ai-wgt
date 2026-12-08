from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from src.auth.dependencies import get_current_user
from src.models.content import MediaType, VideoFile
from src.schemas.common import MessageResponse
from src.schemas.video import VideoCreate, VideoResponse, VideoUpdate
from src.services.content_service import ChangeResult, ContentService
from src.utils.dependencies import get_content_service

router = APIRouter(prefix="/videos", dependencies=[Depends(get_current_user)])

NOT_FOUND_DETAIL = "Video not found"
FORBIDDEN_DETAIL = "You can only change your own content"


def _raise_for_failure(result: ChangeResult) -> None:
    """Turn a not-found or forbidden result into the matching HTTP error."""
    if result == ChangeResult.NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    if result == ChangeResult.FORBIDDEN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=FORBIDDEN_DETAIL)


@router.post("", response_model=VideoResponse, status_code=status.HTTP_201_CREATED)
def create_video(
    payload: VideoCreate,
    current_user: dict = Depends(get_current_user),
    service: ContentService = Depends(get_content_service),
) -> dict:
    """Create a draft video owned by the logged-in user."""
    video = VideoFile(**payload.model_dump(), author_id=current_user["id"])
    return service.create_content(video, current_user)


@router.get("", response_model=list[VideoResponse])
def list_videos(
    current_user: dict = Depends(get_current_user),
    service: ContentService = Depends(get_content_service),
) -> list[dict]:
    """List published videos plus the logged-in user's own drafts."""
    return service.list_content(MediaType.VIDEO, current_user)


@router.get("/{video_id}", response_model=VideoResponse)
def get_video(
    video_id: str,
    current_user: dict = Depends(get_current_user),
    service: ContentService = Depends(get_content_service),
) -> dict:
    """Return one video the user may see."""
    video = service.get_content(MediaType.VIDEO, video_id, current_user)
    if video is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=NOT_FOUND_DETAIL)
    return video


@router.patch("/{video_id}", response_model=MessageResponse)
def update_video(
    video_id: str,
    payload: VideoUpdate,
    current_user: dict = Depends(get_current_user),
    service: ContentService = Depends(get_content_service),
) -> dict:
    """Update the author's own video."""
    try:
        result = service.update_content(
            MediaType.VIDEO, video_id, payload.model_dump(exclude_unset=True), current_user
        )
    except ValidationError as error:
        # Same 422 shape as FastAPI's own request validation errors.
        raise RequestValidationError(error.errors(include_url=False, include_input=False)) from error
    _raise_for_failure(result)
    if result == ChangeResult.NO_CHANGES:
        return {"message": "No changes made"}
    return {"message": "Video updated"}


@router.delete("/{video_id}", response_model=MessageResponse)
def delete_video(
    video_id: str,
    current_user: dict = Depends(get_current_user),
    service: ContentService = Depends(get_content_service),
) -> dict:
    """Delete a video if the user is its author or an admin."""
    result = service.delete_content(MediaType.VIDEO, video_id, current_user)
    _raise_for_failure(result)
    return {"message": "Video deleted"}
