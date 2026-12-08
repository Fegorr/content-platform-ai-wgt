from pydantic import BaseModel


class MessageResponse(BaseModel):
    """A short text message returned after an update or delete."""

    message: str
