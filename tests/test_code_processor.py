import pytest
from unittest.mock import Mock, patch, AsyncMock
from services.code_processor import CodeProcessor
import prompts

class TestCodeProcessor:
    def test_init_without_logger(self):
        processor = CodeProcessor()
        assert processor.logger is not None
        assert processor.logger.name == 'services.code_processor'

    def test_init_with_custom_logger(self):
        mock_logger = Mock()
        processor = CodeProcessor(logger=mock_logger)
        assert processor.logger == mock_logger

    @pytest.mark.parametrize(
        'code,expected_error', [
            ('', 'Код не может быть пустым'),
            ('x = 3', 'Код слишком короткий'),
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
        test_code = '''def hello():
        """Функция приветствия"""
        return "world"
        '''
        test_mode = 'Ревью Кода'
        test_user_id = 123

        mock_logger = Mock()
        processor = CodeProcessor(logger=mock_logger)

        mock_response = 'Отличный код! Все соответствует стандартам!'
        with patch('services.code_processor.generate', new_callable=AsyncMock) as mock_generate:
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
            
            # Используем новую функцию для получения данных режима
            mode_data = prompts.get_mode_by_key_or_title(test_mode)
            expected_description = mode_data['description']
            assert expected_description.lower() in call_args.lower()
            
            assert test_code in call_args
            mock_logger.info.assert_called()
            assert not mock_logger.error.called
    
    @pytest.mark.asyncio
    async def test_process_api_error(self):
        test_code = '''
        def test_function():
        print("Hello, World!")
        return 42
        '''
        processor = CodeProcessor()
        test_exception = Exception('API timeout')
        
        with patch('services.code_processor.generate', side_effect=test_exception, new_callable=AsyncMock):
            result = await processor.process(
                code=test_code,
                mode='Ревью Кода',
                user_id=123
            )
            assert result['success'] is False
            assert 'внутренняя ошибка' in result['message'].lower()
            assert 'error' in result
            assert result['error'] == str(test_exception)

    @pytest.mark.parametrize('mode, expected_description', [
        ('Ревью Кода', 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.'),
        ('Добавление комментариев', 'Добавь комментарии к коду, объясняя логику.'),
        ('Объяснить код', 'Объясни этот код для лучшего понимания.'),
        ('Неизвестный режим', 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.')  # default
    ])
    def test_build_prompt(self, mode, expected_description):
        test_code = 'def example():\n    print("hello world!")'
        processor = CodeProcessor()
        prompt = processor._build_prompt(test_code, mode)
        
        assert test_code in prompt
        assert '```' in prompt
        
        # Используем новую функцию для получения данных режима
        mode_data = prompts.get_mode_by_key_or_title(mode)
        assert mode_data['description'] in prompt
    
    @pytest.mark.asyncio
    async def test_process_with_none_user_id(self):
        processor = CodeProcessor()
        test_code = 'def test():\n    x = 1 + 1\n    print(x)'
        with patch('services.code_processor.generate', new_callable=AsyncMock, return_value='OK'):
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
        result = await processor.process(
            code=test_code,
            mode='Ревью Кода',
            user_id=456
        )
        assert result['success'] is False
        assert 'код слишком короткий' in result['message'].lower()
    
    @pytest.mark.asyncio
    async def test_process_not_like_code(self):
        processor = CodeProcessor()
        test_code = 'Это просто текст, который не похож на код. Он не содержит никаких ключевых слов программирования'
        result = await processor.process(
            code=test_code,
            mode='Ревью Кода',
            user_id=123
        )
        assert result['success'] is False
        assert 'не похож' in result['message'].lower() or 'код' in result['message'].lower()
    
    @pytest.mark.asyncio
    async def test_process_looks_like_code_but_short(self):
        processor = CodeProcessor()
        test_code = 'def f(): pass'
        result = await processor.process(
            code=test_code,
            mode='Ревью Кода',
            user_id=123
        )
        assert result['success'] is False
        assert 'коротк' in result['message'].lower()

    @pytest.mark.parametrize('code,expected', [
        ('def hello():\n    return "world"', True),
        ('x = 5 + 3', True),
        ('if condition:\n    do_something()', True),
        ('for i in range(10):\n    print(i)', True),
        ('Это просто текст', False),
        ('', False),
        ('   ', False),
        ('# Это комментарий', False),
        ('a' * 30, False),
    ])
    def test_looks_like_code(self, code, expected):
        processor = CodeProcessor()
        result = processor.looks_like_code(code)
        assert result == expected
    
    def test_build_prompt_uses_prompts_module(self):
        processor = CodeProcessor()
        test_code = 'print("test")'
        test_cases = [
            ('Ревью Кода', 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.'),
            ('Добавление комментариев', 'Добавь комментарии к коду, объясняя логику.'),
            ('Объяснить код', 'Объясни этот код для лучшего понимания.'),
        ]
        
        for mode_title, expected_description in test_cases:
            prompt = processor._build_prompt(test_code, mode_title)
            assert expected_description in prompt
            assert test_code in prompt
            assert '```' in prompt
        
        prompt = processor._build_prompt(test_code, 'Неизвестный режим')
        default_mode_data = prompts.get_mode_by_key_or_title('code_review')
        assert default_mode_data['description'] in prompt