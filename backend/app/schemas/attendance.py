from typing import Literal

from pydantic import BaseModel, Field

from app.core.config import GROUP
from app.schemas.groups import GroupCode


class NewLesson(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    group: GroupCode = GROUP
    minutes: int = Field(default=15, ge=1, le=180)


class Mark(BaseModel):
    lesson_id: int = Field(gt=0, le=2**63 - 1)
    token: str = Field(pattern=r"^[a-f0-9]{32}$")


class Correction(BaseModel):
    status: Literal["present", "absent"]
