import os

from services.content_detector import ContentDetector

CODE_EXTENSIONS = {
    '.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt',
    '.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.env',
    '.log', '.diff', '.patch',
}

class FileIngestionService:
    def __init__(self, context_manager, code_processor):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = ContentDetector()

    async def process_single_file(self, user_id: int, file_name: str, file_bytes):
        ext = os.path.splitext(file_name)[1].lower()

        if ext not in CODE_EXTENSIONS:
            return {
                'ok': False,
                'kind': 'unsupported_file',
                'message': 'Не поддерживаемый формат'
            }

        try:
            if isinstance(file_bytes, bytes):
                code_text = file_bytes.decode('utf-8').strip()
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
                'message': 'Не удалось прочитать файл в кодировке UTF-8.'
            }

        detection = self.content_detector.detect(
            code_text,
            filename=file_name,
        )

        if detection.kind == 'empty':
            return {
                'ok': False,
                'kind': 'empty_file',
                'message': 'Пустой файл'
            }

        if len(code_text) < 20:
            return {
                'ok': False,
                'kind': 'short_file',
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

        language = (
            detection.language_hint
            or self.context_manager._detect_language(code_text)
            or 'text'
        )

        await self.context_manager.save_context(
            user_id,
            code_text,
            mode=None,
            language=language,
            is_from_file=True,
            metadata={
                'source_file': file_name,
                'detected_kind': detection.kind,
                'detected_confidence': detection.confidence,
                'detected_reasons': detection.reasons,
            }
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

        return {
            'ok': True,
            'kind': 'summary_ok',
            'summary_text': result['message'],
            'language': language,
            'detected_kind': detection.kind,
        }