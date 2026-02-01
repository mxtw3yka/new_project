import pytest
from unittest.mock import Mock, patch, AsyncMock
from services.code_processor import CodeProcessor



class TestCodeProcessor:
    def test_init_without_logger(self):
        processor = CodeProcessor()
        assert processor.logger is not None
        assert processor.logger.name == 'services.code_processor'

    def test_init_with_custom_logger(self):  # Исправлено: было text_init
        mock_logger = Mock()
        processor = CodeProcessor(logger=mock_logger)
        assert processor.logger == mock_logger

    @pytest.mark.parametrize(
        'code,expected_error', [
            ('', 'Код не может быть пустым'),
            ('a' * 5000, 'Код слишком длинный')
        ])
    @pytest.mark.asyncio
    async def test_process_validation_errors(self, code, expected_error):
        processor = CodeProcessor()

        result = await processor.process(
            code=code,
            mode='Ревью Кода',
            user_id=123
        )
        assert result['success'] is False
        assert expected_error in result['message']
    @pytest.mark.asyncio
    async def test_process_success(self):
        test_code = 'def hello():\n   return "world"'
        test_mode = 'Ревью Кода'
        test_user_id = 123

        mock_logger = Mock()
        processor = CodeProcessor(logger=mock_logger)

        mock_response = 'Отличный код! Все соответствует стандартам!'
        with patch('services.code_processor.generate', new_callable=AsyncMock) as mock_generate:  # Исправлено
            mock_generate.return_value = mock_response
            result = await processor.process(
                code=test_code,
                mode=test_mode,
                user_id=test_user_id
            )
            assert result['success'] is True
            assert 'message' in result
            assert 'token_used' in result
            assert 'error' not in result

            assert result['message'] == mock_response
            mock_generate.assert_called_once()
            call_args = mock_generate.call_args[0][0]
            assert 'code review' in call_args.lower()
            assert test_code in call_args
            mock_logger.info.assert_called()
            assert not mock_logger.error.called
    @pytest.mark.asyncio
    async def test_process_api_error(self):
        test_code = 'def test(): pass'
        processor = CodeProcessor()

        test_exception = Exception('API timeout')
        with patch('services.code_processor.generate', side_effect=test_exception, new_callable=AsyncMock):  # Исправлено
            result = await processor.process(
                code=test_code,
                mode='Ревью Кода',
                user_id=123
            )

            assert result['success'] is False
            assert 'внутренняя ошибка' in result['message'].lower()
            assert 'error' in result
            assert result['error'] == str(test_exception)

    @pytest.mark.parametrize('mode, expected_keyword', [
        ('Ревью Кода', 'code review'),
        ('Добавить комментарии', 'комментарии'),
        ('Рефакторинг', 'улучшения'),
        ('Неизвестный режим', 'Проанализируй')
    ])
    def test_build_prompt(self, mode, expected_keyword):  # Исправлено: было build_promt
        test_code = 'print("hello")'
        processor = CodeProcessor()
        prompt = processor._build_prompt(test_code, mode)  # Исправлено
        assert test_code in prompt
        assert expected_keyword.lower() in prompt.lower()
    @pytest.mark.asyncio
    async def test_process_with_none_user_id(self):
        processor = CodeProcessor()
        test_code = 'x = 1 + 1'
        with patch('services.code_processor.generate', new_callable=AsyncMock, return_value='OK'):  # Исправлено
            result = await processor.process(
                code=test_code,
                mode='Ревью Кода',
                user_id=None
            )
            assert result['success'] is True
    @pytest.mark.asyncio
    async def test_process_very_short_code(self):
        processor = CodeProcessor()
        test_code = 'a = 1'
        with patch('services.code_processor.generate', new_callable=AsyncMock, return_value='Короткий код'):  # Исправлено
            result = await processor.process(
                code=test_code,
                mode='Ревью Кода',
                user_id=456
            )
            assert result['success'] is True
            assert result['message'] == 'Короткий код'