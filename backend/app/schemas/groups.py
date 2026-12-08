from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

GroupCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9-]{1,16}$")]
GroupTitle = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
MemberName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
VkId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class NewGroup(BaseModel):
    code: GroupCode
    title: GroupTitle = ""


class GroupUpdate(BaseModel):
    title: GroupTitle
    archived: bool


class MemberInput(BaseModel):
    name: MemberName
    vk_id: VkId | None = None


class LeaderInput(BaseModel):
    student_id: Annotated[int, Field(gt=0, le=2**63 - 1)] | None


class BulkMembers(BaseModel):
    names: list[MemberName] = Field(min_length=1, max_length=250)
