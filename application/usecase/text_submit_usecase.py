from application.dto.text_submit import SubmitTextCommand, SubmitTextResult
from services.language_detection_service import LanguageDetectionService


class SubmitTextUseCase:
    def __init__(
        self,
        code_processor,
        context_manager,
        content_detector,
        language_detection_service: LanguageDetectionService | None = None,
    ):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = content_detector
        self.language_detection_service = (
            language_detection_service or LanguageDetectionService()
        )

    async def execute(self, cmd: SubmitTextCommand) -> SubmitTextResult:
        text = (cmd.text or "").strip()

        if text.startswith('/'):
            return SubmitTextResult(kind='command_input')

        if not text:
            return SubmitTextResult(kind='invalid_input')

        if len(text) < 20:
            return SubmitTextResult(kind='short_input')

        detection = self.content_detector.detect(text)

        if detection.kind in {'plain_text', 'unknown'}:
            return SubmitTextResult(
                kind='not_code',
                detected_kind=detection.kind,
            )

        if detection.kind == "json_data":
            mode = "json_analysis"
        elif detection.kind in {"log", "config"}:
            mode = "explain"
        else:
            mode = cmd.selected_mode or "code_review"

        language = detection.language_hint or self.language_detection_service.detect(text)

        language = (
            detection.language_hint
            or self.language_detection_service.detect(text)
            or "text"
        )

        await self.context_manager.save_context(
            cmd.user_id,
            text,
            mode=mode,
            language=language,
            metadata={
                'detected_kind': detection.kind,
                'detected_confidence': detection.confidence,
                'detected_reasons': detection.reasons,
            },
            is_from_file=False
        )

        try:
            summary_result = await self.code_processor.quick_summary(
                code=text,
                language=language,
                detected_kind=detection.kind
            )
        except Exception:
            return SubmitTextResult(
                kind="summary_error",
                mode=mode,
                language=language,
                detected_kind=detection.kind,
                error_message="Не удалось подготовить краткий обзор. Попробуйте ещё раз.",
            )

        if not summary_result['success']:
            return SubmitTextResult(
                kind='summary_error',
                mode=mode,
                language=language,
                detected_kind=detection.kind,
                error_message=summary_result['message'],
            )

        return SubmitTextResult(
            kind='summary_ok',
            mode=mode,
            language=language,
            detected_kind=detection.kind,
            summary_text=summary_result['message']
        )