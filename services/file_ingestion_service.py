import os
CODE_EXTENSIONS = {'.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt'}
class FileIngestionService:
    def __init__(self, context_manager, code_processor):
        self.code_processor = code_processor
        self.context_manager = context_manager

    async def process_single_file(self, user_id: int, file_name: str, file_bytes):
        ext = os.path.splitext(file_name)[1].lower()
        if ext not in CODE_EXTENSIONS:
            return {
                'ok': False,
                "kind": 'unsupported_file',
                'message': 'Не поддерживаемый формат'
            }
        
        try:
            if isinstance(file_bytes, bytes):
                code_text = file_bytes.decode('utf-8').strip( )
            elif isinstance(file_bytes, str):
                code_text = file_bytes.strip()
            else:
                return {
                    'ok': False,
                    'kind': 'unsupported_file_content',
                    'message': 'Битый файл'
                }
        except UnicodeDecodeError:
            return {
                'ok': False,
                'kind': 'decode_error',
                'message': '❌ Ошибка: Не удалось прочитать файл в кодировке UTF-8.'
            }
        if not code_text:
            return {
                'ok': False,
                'kind': 'empty_file',
                'message': 'Пустой файл'
            }
        if len(code_text) < 20:
            return {
                'ok': False,
                'kind': 'short_file',
                'message': 'Код слишком короткий для анализа'
            }
        if not self.code_processor.looks_like_code(code_text):
            return {
                'ok': False,
                'kind': 'not_code',
                'message': "🤔 Это не похоже на программный код.\n\n"
            "Я понимаю код, который содержит:\n"
            "• def / function / class / public void\n"
            "• переменные, циклы, условия\n"
            "• операторы = += -> : // и т.п.\n\n"
            }
        language = self.context_manager._detect_language(code_text)
        await self.context_manager.save_context(
            user_id,
            code_text,
            mode=None,
            language=language,
            is_from_file=True,
            metadata={'source_file': file_name}
        )
        result = await self.code_processor.quick_summary(
            code=code_text,
            language=language
        )
        if not result['success']:
            return {
                'ok': False,
                'kind': 'summary_error',
                'message': result['message']
            }
        else:
            return {
                'ok': True,
                'kind': 'summary_ok',
                'summary_text': result['message']
            }



