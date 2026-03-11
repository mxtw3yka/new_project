from services.code_processor import CodeProcessor
from context.context_manager import ContextManager

class AnalysisService:
    def __init__(self, code_processor, context_manager):
        self.code_processor = code_processor
        self.context_manager = context_manager

    async def submit_text_code(self, text: str, user_id: int):
        user_text = text
        if not user_text:
            return {
                'ok': False,
                'kind': 'invalid_input',
                'message': 'Нет кода для анализа'
            }
        strippred_text = user_text.strip()
        if strippred_text.startswith('/'):
            return {
                'ok': False,
                'kind': 'command_input',
                'message': 'Это команда, а не код'
            }
        if len(strippred_text) < 20:
            return {
                'ok': False,
                'kind': 'short_input',
                'message': 'Код слишком короткий для анализа'
            }
        if not self.code_processor.looks_like_code(strippred_text):
            return {
                'ok': False,
                'kind': 'not_code',
                'message': "🤔 Это не похоже на программный код.\n\n"
                "Я понимаю код, который содержит:\n"
                "• def / function / class / public void\n"
                "• переменные, циклы, условия\n"
                "• операторы = += -> : // и т.п.\n\n"
            }
        language = self.context_manager._detect_language(strippred_text)
        await self.context_manager.save_context(
            user_id=user_id,
            code=strippred_text,
            mode=None,
            language=language,
            is_from_file=False,
        )
        try:
            summary = await self.code_processor.quick_summary(
                code=strippred_text,
                language=language
            )
            return {
                'ok': True,
                'kind': 'summary_ok',
                'summary_text': summary['message'],
                'language': language
            }
        except Exception as e:
            return {
                'ok': False,
                'kind': 'summary_error',
                'message': f'При обработке произошла ошибка {e}'
            }
        