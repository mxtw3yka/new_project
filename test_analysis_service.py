import pytest
from services.analysis_service import AnalysisService

class FakeCodeProcessor:
    def __init__(self, look_like=True, summary_result=None, summary_exception=None):
        self.look_like = look_like
        self.summary_result = summary_result or {'success': True, 'message': 'summary'}
        self.summary_exception = summary_exception

    def looks_like_code(self, code: str) -> bool:
        return self.look_like
    
    async def quick_summary(self, code: str, language: str):
        if self.summary_exception:
            raise self.summary_exception
        return self.summary_result
    
class FakeContextManager:
    def __init__(self, language='Python'):
        self.language = language
        self.saved = None

    def _detect_language(self, text: str) -> str:
        return self.language
    
    async def save_context(self, user_id, code, mode=None, language=None, metadata=None, is_from_file=False):
        self.saved = {
            "user_id": user_id,
            "code": code,
            "mode": mode,
            "language": language,
            "metadata": metadata,
            "is_from_file": is_from_file
        }
@pytest.mark.asyncio
async def test_submit_text_code_success():
    code_processor = FakeCodeProcessor(look_like=True, summary_result={'success': True, 'message': 'Краткое summary'})
    context_manager = FakeContextManager(language='Python')
    service = AnalysisService(code_processor, context_manager)

    result = await service.submit_text_code('print("hello, mirea!")', 123)
    assert result['ok'] is True
    assert result['kind'] is 'summary_ok'
    assert result['summary_text'] == 'Краткое summary'
    assert result['language'] == 'Python'
    assert context_manager.saved['user_id'] == 123
    assert context_manager.saved is not None
    assert context_manager.saved['mode'] is None

@pytest.mark.asyncio
async def test_submit_text_command_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())
    result = await service.submit_text_code('/clear', 123)
    assert result['ok'] is False
    assert result['message'] == 'Это команда, а не код'
    assert result['kind'] == 'command_input'

@pytest.mark.asyncio
async def test_submit_text_short_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())
    result = await service.submit_text_code('print(2**2)', 123)
    assert result['ok'] is False
    assert result['message'] == 'Код слишком короткий для анализа'
    assert result['kind'] == 'short_input'

@pytest.mark.asyncio
async def test_submit_text_not_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())
    result = await service.submit_text_code('', 123)
    assert result['ok'] is False
    assert result['message'] == 'Нет кода для анализа'
    assert result['kind'] == 'invalid_input'

@pytest.mark.asyncio
async def test_submit_text_not_look_like_code():
    service = AnalysisService(FakeCodeProcessor(look_like=False), FakeContextManager())
    result = await service.submit_text_code('Это просто обычный текст, а не программный код', 123)
    assert result['ok'] is False
    assert result['kind'] == 'not_code'

@pytest.mark.asyncio
async def test_submit_text_summary_error():
    service = AnalysisService(FakeCodeProcessor(look_like=True, summary_exception=RuntimeError('boom')), FakeContextManager())
    result = await service.submit_text_code('print("hello, world!")', 123)
    assert result['ok'] is False
    assert result['kind'] == 'summary_error'