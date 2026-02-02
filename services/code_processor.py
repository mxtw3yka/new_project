import logging
from typing import Optional, Dict
from config import config
from generate import generate

class CodeProcessor:
    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or logging.getLogger(__name__)
        self.logger.info('CodeProcessor иництализирован')

    async def process(
            self,
            code: str,
            mode: str,
            user_id: Optional[int] = None
    ) -> Dict[str, any]:
        self.logger.info(f'Начата обработка кода для user_{user_id}, режим: {mode}')
        try:
            if not code or code.strip() == '':
                return {
                    'success': False,
                    'message': 'Код не может быть пустым'
                }
            if len(code) < config.min_message_len:
                return {
                    'success': False,
                    'message': f'Код слишком короткий. Минимум: {config.min_message_len}'
                }
            if len(code) > config.max_message_len:
                return {
                    'success': False,
                    'message': f'Код слишком длинный. Максимум: {config.max_message_len} символов'
                }
            prompt = self._build_prompt(code, mode)
            response = await generate(prompt)
            self.logger.info(f'Успешная обработка для user_{user_id}, токены: {len(response)}')

            return {
                'success': True,
                'message': response,
                'token_used': len(response) // 4
            }
        except Exception as e:
            self.logger.error(f'Ошибка обработки для user_{user_id}: {e}', exc_info=True)
            return {
                'success': False,
                'message': 'Произошла внутренняя ошибка при обработке кода',
                'error': str(e)
            }
    def _build_prompt(self, code: str, mode: str) -> str:
        mode_descriptions = {
            'Ревью Кода': 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.',
            'Добавить комментарии': 'Добавь комментарии к коду, объясняя логику.',
            'Рефакторинг': 'Предложи улучшения для этого кода.' 
        }
        descriptions = mode_descriptions.get(mode, 'Проанализируй этот код')
        return f'{descriptions}\n\nКод:\n```\n{code}\n```'