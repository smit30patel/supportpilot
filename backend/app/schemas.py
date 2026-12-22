"""Request and response models for SupportPilot's own API."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
