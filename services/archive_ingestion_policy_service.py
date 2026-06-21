from pathlib import PurePosixPath

from application.dto.archive_member_policy import (
    ArchiveMemberPolicyCommand,
    ArchiveMemberPolicyResult,
)
from services.archive_policy import (
    MAX_ARCHIVE_TEXT_CHARS,
    MIN_ARCHIVE_TEXT_CHARS,
    SKIP_ARCHIVE_DIR_NAMES,
    SKIP_ARCHIVE_FILENAMES,
)
from services.file_content_service import FileContentService


class ArchiveIngestionPolicyService:
    def __init__(
        self,
        file_content_service: FileContentService | None = None,
        *,
        min_text_chars: int = MIN_ARCHIVE_TEXT_CHARS,
        max_text_chars: int = MAX_ARCHIVE_TEXT_CHARS,
    ) -> None:
        self.file_content_service = file_content_service or FileContentService()
        self.min_text_chars = min_text_chars
        self.max_text_chars = max_text_chars

    def normalize_member_name(self, name: str | None) -> str:
        normalized = (name or "").strip().replace("\\", "/")

        while normalized.startswith("./"):
            normalized = normalized[2:]

        return normalized.strip("/")

    def normalize_member_content(self, content: str | None) -> str:
        return self.file_content_service.normalize_text(content)

    def should_skip_path(self, path: str) -> bool:
        normalized = self.normalize_member_name(path)
        if not normalized:
            return True

        parts = [part.lower() for part in PurePosixPath(normalized).parts]
        if not parts:
            return True

        file_name = parts[-1]
        if file_name in SKIP_ARCHIVE_FILENAMES:
            return True

        return any(part in SKIP_ARCHIVE_DIR_NAMES for part in parts[:-1])

    def evaluate_member(
        self,
        cmd: ArchiveMemberPolicyCommand,
    ) -> ArchiveMemberPolicyResult:
        normalized_name = self.normalize_member_name(cmd.name)
        normalized_content = self.normalize_member_content(cmd.content)
        content_len = len(normalized_content)

        if self.should_skip_path(normalized_name):
            return ArchiveMemberPolicyResult(
                action="skip",
                reason="garbage_path",
                normalized_name=normalized_name,
                normalized_content=normalized_content,
                content_len=content_len,
            )

        if not normalized_content:
            return ArchiveMemberPolicyResult(
                action="skip",
                reason="empty_content",
                normalized_name=normalized_name,
                normalized_content=normalized_content,
                content_len=content_len,
            )

        if content_len < self.min_text_chars:
            return ArchiveMemberPolicyResult(
                action="skip",
                reason="short_content",
                normalized_name=normalized_name,
                normalized_content=normalized_content,
                content_len=content_len,
            )

        if content_len > self.max_text_chars:
            return ArchiveMemberPolicyResult(
                action="skip",
                reason="too_large",
                normalized_name=normalized_name,
                normalized_content=normalized_content,
                content_len=content_len,
            )

        if self.file_content_service.looks_like_unsupported_text_content(normalized_content):
            return ArchiveMemberPolicyResult(
                action="skip",
                reason="binary_like",
                normalized_name=normalized_name,
                normalized_content=normalized_content,
                content_len=content_len,
            )

        return ArchiveMemberPolicyResult(
            action="accept",
            reason="ok",
            normalized_name=normalized_name,
            normalized_content=normalized_content,
            content_len=content_len,
        )