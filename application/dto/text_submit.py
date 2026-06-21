from dataclasses import dataclass
from typing import Literal

SubmitSource = Literal["telegram_text"]
SubmitTextKind = Literal[
    "command_input",
    "invalid_input",
    "short_input",
    "not_code",
    "summary_ok",
    "summary_error",
]


@dataclass(slots=True)
class SubmitTextCommand:
    user_id: int
    text: str
    selected_mode: str
    source: SubmitSource = "telegram_text"


@dataclass(slots=True)
class SubmitTextResult:
    kind: SubmitTextKind
    mode: str | None = None
    language: str | None = None
    detected_kind: str | None = None
    summary_text: str | None = None
    error_message: str | None = None
