from pathlib import Path

from application.dto.single_file_ingestion import (
    FileIngestionCommand,
    FileIngestionResult,
)
from services.archive_policy import is_supported_single_file
from services.file_content_service import FileContentService
from services.language_detection_service import LanguageDetectionService


class FileIngestionUseCase:
    DEFAULT_SUPPORTED_EXTENSIONS = {
        "py",
        "js",
        "ts",
        "tsx",
        "jsx",
        "java",
        "kt",
        "kts",
        "go",
        "rs",
        "cpp",
        "c",
        "h",
        "hpp",
        "cs",
        "php",
        "rb",
        "swift",
        "scala",
        "sql",
        "sh",
        "bash",
        "zsh",
        "ps1",
        "yaml",
        "yml",
        "json",
        "json5",
        "toml",
        "ini",
        "cfg",
        "conf",
        "env",
        "xml",
        "html",
        "css",
        "scss",
        "md",
        "txt",
        "log",
        "dockerfile",
    }

    def __init__(
        self,
        code_processor,
        context_manager,
        content_detector,
        supported_extensions: set[str] | None = None,
        file_content_service: FileContentService | None = None,
        language_detection_service: LanguageDetectionService | None = None,
    ):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = content_detector
        self.file_content_service = file_content_service or FileContentService()
        self.language_detection_service = (
            language_detection_service or LanguageDetectionService()
        )

        # Оставлено для обратной совместимости:
        # если кто-то явно передал кастомный набор расширений — используем его.
        self.supported_extensions = (
            {
                ext.lower().lstrip(".")
                for ext in (supported_extensions or self.DEFAULT_SUPPORTED_EXTENSIONS)
            }
            if supported_extensions is not None
            else None
        )

    async def execute(self, cmd: FileIngestionCommand) -> FileIngestionResult:
        filename = (cmd.filename or "").strip()
        file_bytes = cmd.file_bytes or b""

        if not self._is_supported_file(filename):
            return FileIngestionResult(
                kind="unsupported_file",
                error_message="Этот тип файла пока не поддерживается.",
            )

        text = self._decode_file_bytes(file_bytes)
        if text is None:
            return FileIngestionResult(
                kind="decode_error",
                error_message="Не удалось декодировать содержимое файла.",
            )

        if self._looks_like_unsupported_file_content(text):
            return FileIngestionResult(
                kind="unsupported_file_content",
                error_message="Файл похож на бинарный или неподходящий для текстового анализа контент.",
            )

        text = self.file_content_service.normalize_text(text)

        if not text:
            return FileIngestionResult(
                kind="empty_file",
                error_message="Файл пустой.",
            )

        if len(text) < 20:
            return FileIngestionResult(
                kind="short_file",
                error_message="Файл слишком короткий для анализа.",
            )

        detection = self._detect_content(text, filename=filename)

        if detection.kind in {"plain_text", "unknown"}:
            return FileIngestionResult(
                kind="not_code",
                detected_kind=detection.kind,
                error_message="Файл не похож на технический контент.",
            )

        mode = self._resolve_mode(detection.kind)
        language = (
            detection.language_hint
            or self.language_detection_service.detect(text, filename=filename)
            or "text"
        )

        await self.context_manager.save_context(
            cmd.user_id,
            text,
            mode=mode,
            language=language,
            is_from_file=True,
            metadata={
                "detected_kind": detection.kind,
                "detected_confidence": detection.confidence,
                "detected_reasons": detection.reasons,
                "source_file": filename,
            },
        )

        try:
            summary_result = await self._quick_summary(
                code=text,
                language=language,
                detected_kind=detection.kind,
            )
        except Exception:
            return FileIngestionResult(
                kind="summary_error",
                mode=mode,
                language=language,
                detected_kind=detection.kind,
                error_message="Не удалось подготовить краткий обзор файла.",
            )

        if not summary_result["success"]:
            return FileIngestionResult(
                kind="summary_error",
                mode=mode,
                language=language,
                detected_kind=detection.kind,
                error_message=summary_result["message"],
            )

        return FileIngestionResult(
            kind="summary_ok",
            mode=mode,
            language=language,
            detected_kind=detection.kind,
            summary_text=summary_result["message"],
        )

    def _detect_content(self, text: str, filename: str):
        try:
            return self.content_detector.detect(text, filename=filename)
        except TypeError:
            # Для старых fake/mocks в тестах
            return self.content_detector.detect(text)

    async def _quick_summary(
        self,
        *,
        code: str,
        language: str,
        detected_kind: str,
    ):
        try:
            return await self.code_processor.quick_summary(
                code=code,
                language=language,
                detected_kind=detected_kind,
            )
        except TypeError:
            # Для старых fake/mocks в тестах
            return await self.code_processor.quick_summary(
                code=code,
                language=language,
            )

    def _is_supported_file(self, filename: str) -> bool:
        if not filename:
            return False

        if self.supported_extensions is None:
            return is_supported_single_file(filename)

        ext = Path(filename).suffix.lower().lstrip(".")
        if ext:
            return ext in self.supported_extensions

        special_names = {
            "dockerfile",
            ".env",
            "makefile",
            "procfile",
        }
        return filename.lower() in special_names

    def _decode_file_bytes(self, file_bytes: bytes) -> str | None:
        return self.file_content_service.decode_bytes(file_bytes)

    def _looks_like_unsupported_file_content(self, text: str) -> bool:
        return self.file_content_service.looks_like_unsupported_text_content(text)

    def _resolve_mode(self, detected_kind: str) -> str:
        if detected_kind == "json_data":
            return "json_analysis"

        if detected_kind in {"log", "config"}:
            return "explain"

        return "code_review"