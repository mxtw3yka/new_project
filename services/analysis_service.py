import prompts
from services.content_detector import ContentDetector
from services.mode_routing import get_default_mode_for_kind
class AnalysisService:
    def __init__(self, code_processor, context_manager):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = ContentDetector()

    async def submit_text_code(self, text: str, user_id: int):
        stripped_text = (text or "").strip()

        if stripped_text.startswith('/'):
            return {
                'ok': False,
                'kind': 'command_input',
                'message': 'Это команда, а не контент'
            }

        detection = self.content_detector.detect(stripped_text)
        detection_kind = detection.kind
        default_mode = get_default_mode_for_kind(detection_kind)
        if detection.kind == 'empty':
            return {
                'ok': False,
                'kind': 'invalid_input',
                'message': 'Нет контента для анализа'
            }

        if len(stripped_text) < 20:
            return {
                'ok': False,
                'kind': 'short_input',
                'message': 'Контент слишком короткий для анализа'
            }

        if detection.kind in {'plain_text', 'unknown'}:
            return {
                'ok': False,
                'kind': 'not_code',
                'message': (
                    "🤔 Это не похоже на технический контент.\n\n"
                    "Я могу разбирать:\n"
                    "• код\n"
                    "• diff / patch\n"
                    "• логи\n"
                    "• конфиги\n"
                )
            }

        language = detection.language_hint or self.context_manager._detect_language(stripped_text)

        await self.context_manager.save_context(
            user_id=user_id,
            code=stripped_text,
            mode=default_mode,
            language=language,
            is_from_file=False,
            metadata={
                'detected_kind': detection.kind,
                'detected_confidence': detection.confidence,
                'detected_reasons': detection.reasons,
            }
        )

        try:
            summary = await self.code_processor.quick_summary(
                code=stripped_text,
                language=language or "text",
                detected_kind=detection.kind
            )
            return {
                'ok': True,
                'kind': 'summary_ok',
                'summary_text': summary['message'],
                'language': language,
                'detected_kind': detection.kind,
                'mode_key': default_mode,
                'mode_title': prompts.get_mode_title_by_key(default_mode),
            }
        except Exception as e:
            return {
                'ok': False,
                'kind': 'summary_error',
                'message': 'Не удалось подготовить краткий обзор. Попробуйте ещё раз.'
            }
    async def run_action_on_saved_code(self, user_id: int, action_key: str):
        context = await self.context_manager.get_context(user_id)
        if not context or not context.code:
            return {
                'ok': False,
                'kind': 'missing_context',
                'message': 'Нет контента для анализа'
            }
        mode_key = context.mode or 'code_review'
        mode_data = prompts.get_mode_by_key_or_title(mode_key) or {}
        action_data = mode_data.get('actions', {}).get(action_key)
        if not mode_key:
            return {
                'ok': False,
                'kind': 'unknown_action',
                'message': 'Неизвестное действие'
            }
        button_text = action_data.get('button_text', action_key)
        mode_title = prompts.get_mode_title_by_key(mode_key)

        try:
            result = await self.code_processor.process(
                    code=context.code,
                    mode=mode_key,
                    user_id=user_id,
                    action_key=action_key,
                    is_from_file=context.is_from_file
                )
        except Exception as e:
            return {
                'ok': False,
                'kind': 'process_error',
                'message': 'Не удалось выполнить выбранное действие. Попробуйте ещё раз.'
            }
        if result['success']:
                await self.context_manager.save_context(
                    user_id=user_id,
                    code=context.code,
                    mode=mode_key,
                    language=context.language,
                    is_from_file=context.is_from_file,
                    metadata=context.metadata
                )
                return {
                    'ok': True,
                    'kind': 'action_ok',
                    'message': result['message'],
                    'language': context.language,
                    'mode_key': mode_key,
                    'mode_title': mode_title,
                    'button_text': button_text
                }
        else:
            return {
                'ok': False,
                'kind': 'action_error',
                'message': result['message']
            }


