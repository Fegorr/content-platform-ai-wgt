from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from src.models.content import ContentStatus, MediaType

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class VideoCreate(BaseModel):
    """The fields a client sends to create a video."""

    title: Title
    url: str = Field(min_length=1)
    file_name: str = Field(min_length=1)
    duration: int = Field(gt=0)
    resolution: str = Field(pattern=r"^[0-9]+x[0-9]+$")
    frame_rate: float = Field(gt=0, allow_inf_nan=False)


class VideoUpdate(BaseModel):
    """The fields a client may change on a video; every field is optional."""

    title: Title | None = None
    url: str | None = Field(default=None, min_length=1)
    file_name: str | None = Field(default=None, min_length=1)
    duration: int | None = Field(default=None, gt=0)
    resolution: str | None = Field(default=None, pattern=r"^[0-9]+x[0-9]+$")
    frame_rate: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    status: ContentStatus | None = None


class VideoResponse(BaseModel):
    """A video as returned to the client, with preview, can_edit and can_delete."""

    id: UUID
    title: str
    author_id: UUID
    created_at: datetime
    status: ContentStatus
    media_type: MediaType
    url: str
    file_name: str
    duration: int
    resolution: str
    frame_rate: float
    preview: str
    can_edit: bool
    can_delete: bool
