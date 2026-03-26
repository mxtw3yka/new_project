from dataclasses import dataclass
from typing import Literal, TypeAlias, TypedDict

ArchiveIngestionKind = Literal[
    "unsupported_archive",
    "empty_archive",
    "no_valid_code_files",
    "too_many_files",
    "too_many_accepted_files",
    "archive_too_large",
    "archive_ok",
]

ArchiveFileEntry: TypeAlias = tuple[str, str]


class ArchiveFileSummary(TypedDict, total=False):
    summary: str
    language: str | None
    code_len: int
    detected_kind: str | None
    detected_confidence: float | None
    detected_reasons: list[str] | None
    is_skipped: bool
    skip_reason: str | None


@dataclass(slots=True)
class ArchiveIngestionCommand:
    file_name: str
    user_id: int
    file_bytes: bytes


@dataclass(slots=True)
class ArchiveIngestionResult:
    kind: ArchiveIngestionKind
    files: list[ArchiveFileEntry] | None = None
    summaries: dict[str, ArchiveFileSummary] | None = None
    active_file_name: str | None = None
    active_summary: str | None = None
    error_message: str | None = None
    file_count: int | None = None
    accepted_file_count: int | None = None
    total_text_chars: int | None = None
    limit_value: int | None = None