from io import BytesIO

from application.dto.archive_ingestion import (
    ArchiveIngestionCommand,
    ArchiveIngestionResult,
)
from services.archive_extractor_service import ArchiveExtractorService
from services.archive_policy import get_archive_extension, is_supported_archive
from services.language_detection_service import LanguageDetectionService


class ArchiveIngestionUseCase:
    DEFAULT_ARCHIVE_EXTENSIONS = {".zip", ".rar", ".tar", ".gz", ".tar.gz"}

    def __init__(
        self,
        code_processor,
        context_manager,
        content_detector,
        supported_extensions: set[str] | None = None,
        archive_extensions: set[str] | None = None,
        max_file_size: int | None = None,
        archive_extractor_service: ArchiveExtractorService | None = None,
        language_detection_service: LanguageDetectionService | None = None,
    ):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = content_detector
        self.language_detection_service = (
            language_detection_service or LanguageDetectionService()
        )
        self.archive_extractor_service = archive_extractor_service or ArchiveExtractorService(
            max_file_size=max_file_size or ArchiveExtractorService().max_file_size
        )

        # Оставлено для обратной совместимости, если кто-то явно передаёт свой список архивов
        self.archive_extensions = (
            {
                ext.lower() if ext.startswith(".") else f".{ext.lower()}"
                for ext in archive_extensions
            }
            if archive_extensions is not None
            else None
        )

        # Аргумент больше не должен рулить фильтрацией тут.
        # Фильтрация вынесена в ArchiveExtractorService / archive_policy.
        self.supported_extensions = supported_extensions

    async def execute(self, cmd: ArchiveIngestionCommand) -> ArchiveIngestionResult:
        file_name = (cmd.file_name or "").strip()
        file_bytes = cmd.file_bytes or b""

        if not self._is_supported_archive(file_name):
            return ArchiveIngestionResult(
                kind="unsupported_archive",
                error_message="Неподдерживаемый формат архивов",
            )

        files = await self._extract_archive_files(file_name, file_bytes)

        if not files:
            return ArchiveIngestionResult(
                kind="empty_archive",
                error_message="Архив пуст",
            )

        summaries: dict[str, dict] = {}
        valid_files: list[tuple[str, str, object, str]] = []

        for file_item in files:
            name, raw_content = self._normalize_extracted_file(file_item)
            content = (raw_content or "").strip()

            detection = self._detect_content(content, filename=name)

            if detection.kind == "empty":
                summaries[name] = {
                    "summary": "Пустой файл.",
                    "language": None,
                    "code_len": 0,
                    "detected_kind": detection.kind,
                }
                continue

            if len(content) < 20:
                summaries[name] = {
                    "summary": "Контент слишком короткий для анализа.",
                    "language": None,
                    "code_len": len(content),
                    "detected_kind": detection.kind,
                }
                continue

            if detection.kind in {"plain_text", "unknown"}:
                summaries[name] = {
                    "summary": "Это не похоже на технический контент.",
                    "language": None,
                    "code_len": len(content),
                    "detected_kind": detection.kind,
                }
                continue

            language = (
                detection.language_hint
                or self.language_detection_service.detect(content, filename=name)
                or "text"
            )

            summary_result = await self._quick_summary(
                code=content,
                language=language,
                detected_kind=detection.kind,
            )

            if summary_result["success"]:
                summaries[name] = {
                    "summary": summary_result["message"],
                    "language": language,
                    "code_len": len(content),
                    "detected_kind": detection.kind,
                    "detected_confidence": detection.confidence,
                    "detected_reasons": detection.reasons,
                }
                valid_files.append((name, content, detection, language))
            else:
                summaries[name] = {
                    "summary": "⚠️ Не удалось подготовить краткий обзор файла",
                    "language": language,
                    "code_len": len(content),
                    "detected_kind": detection.kind,
                    "detected_confidence": detection.confidence,
                    "detected_reasons": detection.reasons,
                }

        if not valid_files:
            return ArchiveIngestionResult(
                kind="no_valid_code_files",
                error_message="В архиве не найдено подходящих технических файлов",
            )

        first_name, first_content, first_detection, first_language = valid_files[0]

        await self.context_manager.save_context(
            user_id=cmd.user_id,
            code=first_content,
            mode=None,
            language=first_language,
            is_from_file=True,
            metadata={
                "source_file": first_name,
                "detected_kind": first_detection.kind,
                "detected_confidence": first_detection.confidence,
                "detected_reasons": first_detection.reasons,
            },
        )

        return ArchiveIngestionResult(
            kind="archive_ok",
            active_file_name=first_name,
            active_summary=summaries[first_name]["summary"],
            summaries=summaries,
            files=[(name, content) for name, content, _, _ in valid_files[:20]],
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

    def _normalize_extracted_file(self, item) -> tuple[str, str]:
        if isinstance(item, tuple) and len(item) >= 2:
            return item[0], item[1]

        name = getattr(item, "name", "")
        content = getattr(item, "content", "")
        return name, content

    def _is_supported_archive(self, file_name: str) -> bool:
        if self.archive_extensions is None:
            return is_supported_archive(file_name)

        return self._archive_ext(file_name) in self.archive_extensions

    async def _extract_archive_files(self, file_name: str, file_bytes: bytes):
        ext = self._archive_ext(file_name)

        if ext == ".zip":
            return await self._extract_from_zip(BytesIO(file_bytes))

        if ext == ".rar":
            return await self._extract_from_rar(BytesIO(file_bytes))

        if ext in {".tar", ".gz", ".tar.gz"}:
            return await self._extract_from_tar(BytesIO(file_bytes), file_name)

        return []

    def _archive_ext(self, file_name: str) -> str:
        return get_archive_extension(file_name)

    async def _extract_from_zip(self, zip_content: BytesIO):
        return await self.archive_extractor_service._extract_from_zip(zip_content)

    async def _extract_from_tar(self, tar_content: BytesIO, filename: str):
        return await self.archive_extractor_service._extract_from_tar(
            tar_content,
            filename,
        )

    async def _extract_from_rar(self, rar_content: BytesIO):
        return await self.archive_extractor_service._extract_from_rar(rar_content)