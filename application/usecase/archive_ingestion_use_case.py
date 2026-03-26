import asyncio
from dataclasses import dataclass
from io import BytesIO

from application.dto.archive_ingestion import (
    ArchiveFileSummary,
    ArchiveIngestionCommand,
    ArchiveIngestionResult,
)
from application.dto.archive_member_policy import ArchiveMemberPolicyCommand
from services.archive_extractor_service import ArchiveExtractorService
from services.archive_ingestion_policy_service import ArchiveIngestionPolicyService
from services.archive_policy import (
    MAX_ACCEPTED_ARCHIVE_FILE_COUNT,
    MAX_ARCHIVE_FILE_COUNT,
    MAX_ARCHIVE_TOTAL_TEXT_CHARS,
    get_archive_extension,
    is_supported_archive,
)
from services.content_detector import DetectionResult
from services.language_detection_service import LanguageDetectionService
from services.summary_cache_service import SummaryCacheService


@dataclass(slots=True)
class _PreparedValidFile:
    index: int
    name: str
    content: str
    detection: DetectionResult
    language: str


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
        archive_ingestion_policy_service: ArchiveIngestionPolicyService | None = None,
        summary_cache_service: SummaryCacheService | None = None,
        max_archive_file_count: int = MAX_ARCHIVE_FILE_COUNT,
        max_accepted_archive_file_count: int = MAX_ACCEPTED_ARCHIVE_FILE_COUNT,
        max_archive_total_text_chars: int = MAX_ARCHIVE_TOTAL_TEXT_CHARS,
        max_auto_summary_files: int = 1,
        max_concurrent_summaries: int = 3,
    ):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = content_detector
        self.language_detection_service = (
            language_detection_service or LanguageDetectionService()
        )
        self.archive_ingestion_policy_service = (
            archive_ingestion_policy_service or ArchiveIngestionPolicyService()
        )
        self.summary_cache_service = summary_cache_service
        self.archive_extractor_service = archive_extractor_service or ArchiveExtractorService(
            max_file_size=max_file_size or ArchiveExtractorService().max_file_size
        )

        self.archive_extensions = (
            {
                ext.lower() if ext.startswith(".") else f".{ext.lower()}"
                for ext in archive_extensions
            }
            if archive_extensions is not None
            else None
        )
        self.supported_extensions = supported_extensions

        self.max_archive_file_count = max_archive_file_count
        self.max_accepted_archive_file_count = max_accepted_archive_file_count
        self.max_archive_total_text_chars = max_archive_total_text_chars
        self.max_auto_summary_files = max(1, max_auto_summary_files)
        self.max_concurrent_summaries = max(1, max_concurrent_summaries)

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
                file_count=0,
                accepted_file_count=0,
                total_text_chars=0,
            )

        if len(files) > self.max_archive_file_count:
            return ArchiveIngestionResult(
                kind="too_many_files",
                error_message=(
                    f"В архиве слишком много файлов: {len(files)}. "
                    f"Лимит: {self.max_archive_file_count}."
                ),
                file_count=len(files),
                accepted_file_count=0,
                total_text_chars=0,
                limit_value=self.max_archive_file_count,
            )

        summaries: dict[str, ArchiveFileSummary] = {}
        valid_files: list[_PreparedValidFile] = []

        accepted_file_count = 0
        total_text_chars = 0

        for index, file_item in enumerate(files):
            name, raw_content = self._normalize_extracted_file(file_item)

            policy_result = self.archive_ingestion_policy_service.evaluate_member(
                ArchiveMemberPolicyCommand(
                    name=name,
                    content=raw_content,
                )
            )

            if policy_result.action == "skip":
                summaries[policy_result.normalized_name] = {
                    "summary": self._map_skip_reason_to_summary(policy_result.reason),
                    "language": None,
                    "code_len": policy_result.content_len,
                    "detected_kind": None,
                    "is_skipped": True,
                    "skip_reason": policy_result.reason,
                }
                continue

            accepted_file_count += 1
            if accepted_file_count > self.max_accepted_archive_file_count:
                return ArchiveIngestionResult(
                    kind="too_many_accepted_files",
                    error_message=(
                        "После фильтрации осталось слишком много файлов: "
                        f"{accepted_file_count}. "
                        f"Лимит: {self.max_accepted_archive_file_count}."
                    ),
                    file_count=len(files),
                    accepted_file_count=accepted_file_count,
                    total_text_chars=total_text_chars,
                    limit_value=self.max_accepted_archive_file_count,
                    summaries=summaries,
                )

            name = policy_result.normalized_name
            content = policy_result.normalized_content

            projected_total = total_text_chars + len(content)
            if projected_total > self.max_archive_total_text_chars:
                return ArchiveIngestionResult(
                    kind="archive_too_large",
                    error_message=(
                        "Суммарный объем текста в архиве слишком большой: "
                        f"{projected_total} символов. "
                        f"Лимит: {self.max_archive_total_text_chars}."
                    ),
                    file_count=len(files),
                    accepted_file_count=accepted_file_count,
                    total_text_chars=projected_total,
                    limit_value=self.max_archive_total_text_chars,
                    summaries=summaries,
                )
            total_text_chars = projected_total

            detection = self._detect_content(content, filename=name)

            if detection.kind == "empty":
                summaries[name] = {
                    "summary": "Пустой файл.",
                    "language": None,
                    "code_len": 0,
                    "detected_kind": detection.kind,
                    "detected_confidence": detection.confidence,
                    "detected_reasons": detection.reasons,
                    "is_skipped": True,
                    "skip_reason": "empty_content",
                }
                continue

            if detection.kind in {"plain_text", "unknown"}:
                summaries[name] = {
                    "summary": "Это не похоже на технический контент.",
                    "language": None,
                    "code_len": len(content),
                    "detected_kind": detection.kind,
                    "detected_confidence": detection.confidence,
                    "detected_reasons": detection.reasons,
                    "is_skipped": True,
                    "skip_reason": detection.kind,
                }
                continue

            language = (
                detection.language_hint
                or self.language_detection_service.detect(content, filename=name)
                or "text"
            )

            valid_files.append(
                _PreparedValidFile(
                    index=index,
                    name=name,
                    content=content,
                    detection=detection,
                    language=language,
                )
            )

        if not valid_files:
            return ArchiveIngestionResult(
                kind="no_valid_code_files",
                error_message="В архиве не найдено подходящих технических файлов",
                file_count=len(files),
                accepted_file_count=accepted_file_count,
                total_text_chars=total_text_chars,
                summaries=summaries,
            )

        auto_summary_files = valid_files[: self.max_auto_summary_files]
        passive_files = valid_files[self.max_auto_summary_files :]

        summarized_results = await self._build_summaries_for_files(auto_summary_files)

        for prepared, summary_text in summarized_results:
            summaries[prepared.name] = {
                "summary": summary_text,
                "language": prepared.language,
                "code_len": len(prepared.content),
                "detected_kind": prepared.detection.kind,
                "detected_confidence": prepared.detection.confidence,
                "detected_reasons": prepared.detection.reasons,
            }

        for prepared in passive_files:
            summaries[prepared.name] = {
                "summary": self._build_non_primary_file_message(),
                "language": prepared.language,
                "code_len": len(prepared.content),
                "detected_kind": prepared.detection.kind,
                "detected_confidence": prepared.detection.confidence,
                "detected_reasons": prepared.detection.reasons,
            }

        first_file = valid_files[0]

        await self.context_manager.save_context(
            user_id=cmd.user_id,
            code=first_file.content,
            mode=None,
            language=first_file.language,
            is_from_file=True,
            metadata={
                "source_file": first_file.name,
                "detected_kind": first_file.detection.kind,
                "detected_confidence": first_file.detection.confidence,
                "detected_reasons": first_file.detection.reasons,
            },
        )

        return ArchiveIngestionResult(
            kind="archive_ok",
            active_file_name=first_file.name,
            active_summary=summaries[first_file.name]["summary"],
            summaries=summaries,
            files=[(item.name, item.content) for item in valid_files[:20]],
            file_count=len(files),
            accepted_file_count=accepted_file_count,
            total_text_chars=total_text_chars,
        )

    async def _build_summaries_for_files(
        self,
        files: list[_PreparedValidFile],
    ) -> list[tuple[_PreparedValidFile, str]]:
        if not files:
            return []

        semaphore = asyncio.Semaphore(self.max_concurrent_summaries)

        async def run_one(item: _PreparedValidFile) -> tuple[_PreparedValidFile, str]:
            print(f"[QUEUE] {item.name}")
            async with semaphore:
                print(f"[START] {item.name}")
                summary_text = await self._build_summary_with_cache(
                    content=item.content,
                    language=item.language,
                    detected_kind=item.detection.kind,
                )
                print(f"[END] {item.name}")
                return item, summary_text

        return await asyncio.gather(*(run_one(item) for item in files))

    def _detect_content(self, text: str, filename: str):
        try:
            return self.content_detector.detect(text, filename=filename)
        except TypeError:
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
            return await self.code_processor.quick_summary(
                code=code,
                language=language,
            )

    async def _build_summary_with_cache(
        self,
        *,
        content: str,
        language: str,
        detected_kind: str,
    ) -> str:
        if self.summary_cache_service is not None:
            cached_summary = await self.summary_cache_service.get_summary(
                content=content,
                language=language,
                detected_kind=detected_kind,
            )
            if cached_summary is not None:
                return cached_summary

        try:
            summary_result = await self._quick_summary(
                code=content,
                language=language,
                detected_kind=detected_kind,
            )
        except Exception:
            summary_result = {"success": False, "message": None}

        if summary_result.get("success"):
            summary_text = summary_result["message"]
            if self.summary_cache_service is not None:
                await self.summary_cache_service.set_summary(
                    content=content,
                    language=language,
                    detected_kind=detected_kind,
                    summary=summary_text,
                )
            return summary_text

        return "⚠️ Не удалось подготовить краткий обзор файла"

    def _build_non_primary_file_message(self) -> str:
        return (
            "⏭️ Краткий обзор автоматически строится только для первых "
            "валидных файлов архива. Этот файл доступен для ручного "
            "выбора и дальнейшего анализа."
        )

    def _map_skip_reason_to_summary(self, reason: str | None) -> str:
        mapping = {
            "garbage_path": "Системный или мусорный файл — пропущен.",
            "empty_content": "Пустой файл.",
            "short_content": "Контент слишком короткий для анализа.",
            "too_large": "Файл слишком большой для анализа.",
            "binary_like": "Файл похож на бинарный или поврежденный текст.",
            "unsupported_extension": "Неподдерживаемый тип файла.",
        }
        return mapping.get(reason or "", "Файл пропущен.")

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