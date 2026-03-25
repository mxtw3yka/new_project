from dataclasses import dataclass
from typing import Literal

RunActionKind = Literal[
    "missing_context",
    "unknown_action",
    "process_error",
    "action_error",
    "action_ok",
]


@dataclass(slots=True)
class RunActionCommand:
    user_id: int
    action_key: str


@dataclass(slots=True)
class RunActionResult:
    kind: RunActionKind
    mode: str | None = None
    action_key: str | None = None
    detected_kind: str | None = None
    language: str | None = None
    response_text: str | None = None
    error_message: str | None = None
    query_preview: str | None = None
