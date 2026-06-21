from dataclasses import dataclass
from typing import Literal

ArchiveMemberAction = Literal["accept", "skip"]

ArchiveMemberReason = Literal[
    "ok",
    "garbage_path",
    "empty_content",
    "short_content",
    "too_large",
    "binary_like",
]


@dataclass(slots=True)
class ArchiveMemberPolicyCommand:
    name: str
    content: str | None


@dataclass(slots=True)
class ArchiveMemberPolicyResult:
    action: ArchiveMemberAction
    reason: ArchiveMemberReason
    normalized_name: str
    normalized_content: str
    content_len: int