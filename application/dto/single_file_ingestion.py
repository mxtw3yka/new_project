from dataclasses import dataclass
from typing import Literal

FileKind = Literal[
    "unsupported_file",
    "unsupported_file_content",
    "decode_error",
    "empty_file",
    "short_file",
    "not_code",
    "summary_error",
    "summary_ok",
]


@dataclass(slots=True)
class FileIngestionCommand:
    user_id: int
    filename: str
    file_bytes: bytes


@dataclass(slots=True)
class FileIngestionResult:
    kind: FileKind
    mode: str | None = None
    language: str | None = None
    detected_kind: str | None = None
    summary_text: str | None = None
    error_message: str | None = None
