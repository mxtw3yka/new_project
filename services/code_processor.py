import logging
from typing import Optional, Dict
from config import config
from generate import generate
import prompts
from services.exeptions import CodeValidationError, LLMServiceError
from utils.hashing import compute_hash
from utils.markdown import validate_markdown_pairs

class CodeProcessor:
    def __init__(self, logger: Optional[logging.Logger] = None, redis_client=None):
        self.logger = logger or logging.getLogger(__name__)
        self.redis = redis_client
        self.logger.info('CodeProcessor инициализирован')

    def looks_like_code(self, code: str) -> bool:
        lines = [
            line.strip() for line in code.split('\n')
            if line.strip() and not line.strip().startswith('#')
        ]
        if not lines:
            self.logger.debug("looks_like_code: нет значимых строк")
            return False
        code_keywords = [
            'def', 'class', 'if', 'for', 'while', 'return',
            'import', 'from', 'print', 'function', 'const', 'let', 'var',
            'public', 'private', 'protected', 'void', 'int', 'string',
            '=', '==', '!=', '<', '>', '<=', '>=', '+=', '-=', '*=', '/=',
            '&&', '||', '!', '&', '|', '^', '<<', '>>',
            '{', '}', '[', ']', '(', ')', ':', ';',
            'true', 'false', 'null', 'none', 'nan', 'inf',
        ]
        code_lower = code.lower()
        keyword_count = sum(1 for keyword in code_keywords if keyword in code_lower)
        has_assignment = any(op in code for op in ['=', ':', ':=', '<-'])
        has_logic = any(op in code for op in ['+', '-', '*', '/', '%', '&&', '||'])

        return keyword_count >= 2 or (has_assignment and has_logic)

    async def process(
        self,
        code: str,
        mode: str,
        user_id: Optional[int] = None,
        is_from_file: bool = False,
        action_key: Optional[str] = None
    ) -> Dict[str, any]:
        self.logger.info(
            f'Начата обработка кода для user_{user_id}, режим: {mode}, '
            f'action_key={action_key}, is_from_file={is_from_file}, длина кода={len(code)}'
        )
        try:
            if not code or code.strip() == '':
                self.logger.warning(f"Пустой код от user_{user_id}")
                raise CodeValidationError('Вы прислали пустой файл или сообщение.')

            if len(code) < config.min_message_len:
                self.logger.warning(f"Код слишком короткий ({len(code)} < {config.min_message_len}) от user_{user_id}")
                raise CodeValidationError('Код слишком короткий')

            if is_from_file:
                max_allowed = 1500000
                self.logger.info(f"Режим файла: максимальный размер = {max_allowed} (для текста было бы {config.max_message_len})")
            else:
                max_allowed = config.max_message_len
                self.logger.info(f"Режим текста: максимальный размер = {max_allowed}")

            if len(code) > max_allowed:
                self.logger.warning(f"Код слишком длинный: {len(code)} > {max_allowed} (is_from_file={is_from_file})")
                raise CodeValidationError('Код слишком длинный для анализа.')

            if not self.looks_like_code(code):
                self.logger.warning(f"Код не похож на код (user_{user_id})")
                raise CodeValidationError('Это не похоже на программный код. Пожалуйста проверьте формат.')

        except CodeValidationError as e:
            self.logger.warning(f"Ошибка валидации для user_{user_id}: {e}")
            return {'success': False, 'message': str(e)}

        cache_key = None
        if self.redis:
            try:
                cache_key = self._make_cache_key(code, mode, action_key)
                cached = await self.redis.get(cache_key)
                if cached:
                    self.logger.info(f'Cache hit for user_{user_id}, key={cache_key}')
                    return {
                        'success': True,
                        'message': cached,
                        'cached': True
                    }
                else:
                    self.logger.info(f'Cache miss for user_{user_id}')
            except Exception as e:
                self.logger.error(f'Ошибка при обращении к Redis: {e}')

        try:
            prompt = self._build_prompt(code, mode, action_key)
            response = await generate(prompt, mode)
            if not response:
                self.logger.error(f'Пустой ответ от генерации для user_{user_id}')
                return {'success': False, 'message': 'Нейросеть вернула пустой текст ответа. Попробуйте еще раз.'}
            raw_response = response
            self.logger.info(f'Сырой ответ для user_{user_id}: len={len(raw_response)}')

            cleanup_patterns = [
                r'⛔ СТРОГИЕ ПРАВИЛА:.*?(?=\n\n|$)',
                r'Что разобрать\?.*?(?=\n\n|$)',
                r'^\d+\.\s+НЕ пиши.*?(?=\n\n|$)',
            ]
            import re
            for pattern in cleanup_patterns:
                response = re.sub(pattern, '', response, flags=re.DOTALL | re.IGNORECASE)
            response = validate_markdown_pairs(response).strip()
            self.logger.info(f'Очищенный ответ для user_{user_id}: len={len(response)}')
            if not response:
                self.logger.error(
                    f'Ответ стал пустым после постобработки для user_{user_id}'
                )
                return {
                    'success': False,
                    'message': 'Нейросеть вернула пустой ответ после очистки'
                }
            if self.redis and cache_key:
                try:
                    await self.redis.setex(cache_key, config.cache_ttl, response)
                    self.logger.info(f'Ответ сохранен в кэш, key={cache_key}')
                except Exception as e:
                    self.logger.error(f'Не удалось сохранить ответ в кэш: {e}')

            self.logger.info(f'Успешная обработка для user_{user_id}, длина ответа: {len(response)}')
            return {'success': True, 'message': response}

        except LLMServiceError as e:
            self.logger.error(f'Ошибка LLM сервиса: {e}')
            return {'success': False, 'message': str(e)}
        except Exception as e:
            self.logger.error(f'Необработанная ошибка обработки для user_{user_id}: {e}', exc_info=True)
            return {'success': False, 'message': 'Внутренняя ошибка сервера. Попробуйте позже'}

    def _build_prompt(self, code: str, mode: str, action_key: Optional[str] = None) -> str:
        mode_data = prompts.get_mode_by_key_or_title(mode)
        description = mode_data.get('description', 'Проанализируй этот код')

        if action_key and mode_data and 'actions' in mode_data:
            action_data = mode_data.get('actions', {}).get(action_key, {})
            if action_data and 'prompt' in action_data:
                description = action_data['prompt']

        system_instruction = "\n\n⚠️ ВАЖНО: Отвечай только по существу анализа. НЕ пиши системные правила, инструкции или мета-текст."
        return f'{description}{system_instruction}\n\nКод:\n```\n{code}\n```'

    def _make_cache_key(self, code: str, mode: str, action_key: Optional[str]) -> str:
        code_hash = compute_hash(code)
        base = f'{config.cache_prefix}:{code_hash}:{mode}'
        if action_key:
            base += f':{action_key}'
        return base

    async def quick_summary(self, code: str, language: str) -> Dict[str, any]:
        self.logger.info(f'Генерация quick_summary для языка {language}, длина кода={len(code)}')
        try:
            prompt = prompts.QUICK_SUMMARY_PROMPT.format(code=code)
            response = await generate(prompt, mode='quick_summary')
            if not response or not response.strip():
                return {'success': False, "message": 'Не удалось получить сводку'}
            response = response.strip()
            if not response:
                return {
                    'success': False,
                    'message': "Сводка оказалась пустой"
                }
            summary_data = self._parse_summary(response)
            return {
                'success': True,
                'message': response,
                'bugs_count': summary_data.get('bugs', 0),
                'antipatterns_count': summary_data.get('antipatterns', 0),
                'complexity': summary_data.get('complexity', 'средняя')
            }
        except Exception as e:
            self.logger.error(f'Ошибка в quick_actions_summary: {e}', exc_info=True)
            return {'success': False, "message": 'Ошибка при генерации сводки'}

    def _parse_summary(self, text: str) -> Dict:
        result = {'bugs': 0, 'antipatterns': 0, 'complexity': 'средняя'}
        try:
            import re
            lines = text.split('\n')
            for line in lines:
                line_lower = line.lower()
                if 'багов' in line_lower:
                    match = re.search(r'(\d+)', line)
                    if match:
                        result['bugs'] = int(match.group(1))
                elif 'антипаттернов' in line_lower or 'плохих практик' in line_lower:
                    match = re.search(r'(\d+)', line)
                    if match:
                        result['antipatterns'] = int(match.group(1))
                elif 'сложность:' in line_lower:
                    if 'высокая' in line_lower:
                        result['complexity'] = 'высокая'
                    elif 'выше средней' in line_lower:
                        result['complexity'] = 'выше средней'
                    elif 'низкая' in line_lower:
                        result['complexity'] = 'низкая'
        except:
            pass
        return result