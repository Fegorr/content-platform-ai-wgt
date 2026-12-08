from collections.abc import Mapping
from types import MappingProxyType

from src.models.content import (
    AudioFile,
    BaseContent,
    DocumentFile,
    ImageFile,
    MediaType,
    VideoFile,
)

CONTENT_TYPES: Mapping[MediaType, type[BaseContent]] = MappingProxyType(
    {
        MediaType.VIDEO: VideoFile,
        MediaType.IMAGE: ImageFile,
        MediaType.AUDIO: AudioFile,
        MediaType.DOCUMENT: DocumentFile,
    }
)
