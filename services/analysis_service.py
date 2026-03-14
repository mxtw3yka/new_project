import prompts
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
            is_from_file=False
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
    async def run_action_on_saved_code(self, user_id: int, action_key: str):
        context = await self.context_manager.get_context(user_id)
        if not context or not context.code:
            return {
                'ok': False,
                'kind': 'missing_context',
                'message': 'Нет кода для анализа'
            }
        mode_key = prompts.get_mode_by_action_key(action_key)
        if not mode_key:
            return {
                'ok': False,
                'kind': 'unknown_action',
                'message': 'Неизвестное действие'
            }
        mode_data = prompts.get_mode_by_key_or_title(mode_key) or {}
        action_data = mode_data.get('actions', {}).get(action_key, {})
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
                'message': f'Ошибка: {e}'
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


