import logging
from typing import Optional, Dict
from config import config
from generate import generate
import prompts

class CodeProcessor:
    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or logging.getLogger(__name__)
        self.logger.info('CodeProcessor инициализирован')
    
    def looks_like_code(self, code: str) -> bool:
        lines = [
           line.strip() for line in code.split('\n')
           if line.strip() and not line.strip().startswith('#')
        ]
        if not lines:
            self.logger.debug("looks_like_code: нет значимых строк")  # ✅ перенесено до return
            return False
        code_keywords = [
        # Общие конструкции
        'def ', 'class ', 'if ', 'for ', 'while ', 'return ',
        'import ', 'from ', 'print', 'function', 'const ', 'let ', 'var ',
        'public ', 'private ', 'protected ', 'void ', 'int ', 'string',
        # Операторы и символы
        '=', '==', '!=', '<', '>', '<=', '>=', '+=', '-=', '*=', '/=',
        '&&', '||', '!', '&', '|', '^', '<<', '>>',
        # Структуры
        '{', '}', '[', ']', '(', ')', ':', ';',
        # Типы данных
        'true', 'false', 'null', 'none', 'nan', 'inf',
        ]
        code_lower = code.lower()
        keyword_count = sum(1 for keyword in code_keywords if keyword in code_lower)
        has_assignment = any(op in code for op in ['=',':',':=','<-'])
        has_logic = any(op in code for op in ['+','-','*','/','%','&&','||'])

        return keyword_count >= 2 or (has_assignment and has_logic)

    async def process(
            self,
            code: str,
            mode: str,
            user_id: Optional[int] = None,
            is_from_file: bool = False,
            action_key: Optional[str] = None  # ✅ новый параметр
    ) -> Dict[str, any]:
        self.logger.info(f'Начата обработка кода для user_{user_id}, режим: {mode}, action_key={action_key}, is_from_file={is_from_file}, длина кода={len(code)}')
        try:
            if not code or code.strip() == '':
                self.logger.warning(f"Пустой код от user_{user_id}")
                return {
                    'success': False,
                    'message': 'Код не может быть пустым'
                }
            if len(code) < config.min_message_len:
                self.logger.warning(f"Код слишком короткий ({len(code)} < {config.min_message_len}) от user_{user_id}")
                return {
                    'success': False,
                    'message': f'Код слишком короткий. Минимум: {config.min_message_len}'
                }
            if is_from_file:
                max_allowed = 1500000
                self.logger.info(f"Режим файла: максимальный размер = {max_allowed} (для текста было бы {config.max_message_len})")
            else:
                max_allowed = config.max_message_len
                self.logger.info(f"Режим текста: максимальный размер = {max_allowed}")
            if len(code) > max_allowed:
                self.logger.warning(f"Код слишком длинный: {len(code)} > {max_allowed} (is_from_file={is_from_file})")
                return {
                    'success': False,
                    'message': f'Код слишком длинный. Максимум: {max_allowed} символов'
                }
            
            if not self.looks_like_code(code):
                self.logger.warning(f"Код не похож на код (user_{user_id})")
                return {
                    'success': False,
                    'message': 'Это не похоже на программный код'
                }

            
            prompt = self._build_prompt(code, mode)
            response = await generate(prompt, mode)  # mode передаётся для выбора системного промпта
            self.logger.info(f'Успешная обработка для user_{user_id}, длина ответа: {len(response)}')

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
        mode_data = prompts.get_mode_by_key_or_title(mode)
        description = mode_data.get('description', 'Проанализируй этот код')
        return f'{description}\n\nКод:\n```\n{code}\n```'