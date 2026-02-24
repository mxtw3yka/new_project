import pytest
from unittest.mock import Mock, patch, AsyncMock
from services.code_processor import CodeProcessor
import prompts
from fakeredis.aioredis import FakeRedis
from config import config


class TestCodeProcessor:
    def test_init_without_logger(self):
        """Проверка инициализации без логгера (должен создать свой)."""
        processor = CodeProcessor()
        assert processor.logger is not None
        assert processor.logger.name == 'services.code_processor'

    def test_init_with_custom_logger(self):
        """Проверка инициализации с переданным логгером."""
        mock_logger = Mock()
        processor = CodeProcessor(logger=mock_logger)
        assert processor.logger == mock_logger

    @pytest.mark.parametrize(
        'code,expected_error', [
            ('', 'Вы прислали пустой файл или сообщение.'),
            ('x = 3', 'Код слишком короткий'),
            ('a' * 5000, 'Код слишком длинный для анализа.')
        ])
    @pytest.mark.asyncio
    async def test_process_validation_errors(self, code, expected_error):
        """Проверка ошибок валидации (пустой, короткий, длинный код)."""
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
        """Успешная обработка кода."""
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
            assert 'error' not in result
            assert result['message'] == mock_response

            mock_generate.assert_called_once()
            call_args = mock_generate.call_args[0][0]

            mode_data = prompts.get_mode_by_key_or_title(test_mode)
            expected_description = mode_data['description']
            assert expected_description.lower() in call_args.lower()

            assert test_code in call_args
            mock_logger.info.assert_called()
            assert not mock_logger.error.called

    @pytest.mark.asyncio
    async def test_process_api_error(self):
        """Обработка ошибки при вызове generate (исключение)."""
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
            assert 'error' not in result

    @pytest.mark.parametrize('mode, expected_description', [
        ('Ревью Кода', 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.'),
        ('Добавление комментариев', 'Добавь комментарии к коду, объясняя логику.'),
        ('Объяснить код', 'Объясни этот код для лучшего понимания.'),
        ('Неизвестный режим', 'Сделай code review этого кода. Укажи на ошибки и антипаттерны.')  # default
    ])
    def test_build_prompt(self, mode, expected_description):
        """Проверка формирования промпта для разных режимов."""
        test_code = 'def example():\n    print("hello world!")'
        processor = CodeProcessor()
        prompt = processor._build_prompt(test_code, mode)

        assert test_code in prompt
        assert '```' in prompt

        mode_data = prompts.get_mode_by_key_or_title(mode)
        assert mode_data['description'] in prompt

    @pytest.mark.asyncio
    async def test_process_with_none_user_id(self):
        """Обработка с user_id=None не должна ломаться."""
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
        """Код короче минимальной длины должен вызывать ошибку."""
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
        """Текст, не похожий на код, должен вызывать ошибку."""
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
        """Код, похожий на код, но слишком короткий."""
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
        """Проверка детектора кода."""
        processor = CodeProcessor()
        result = processor.looks_like_code(code)
        assert result == expected

    def test_build_prompt_uses_prompts_module(self):
        """Проверка, что _build_prompt правильно обращается к prompts."""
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


# ---------- Тесты для кэширования (с использованием FakeRedis) ----------

@pytest.fixture
async def redis_client():
    """Фикстура, создающая фейковый Redis клиент для тестов кэширования."""
    client = FakeRedis(decode_responses=True)
    yield client
    await client.flushall()
    await client.close()

@pytest.mark.asyncio
async def test_cache_hit(redis_client):
    """Проверка, что повторный запрос с тем же кодом берётся из кэша."""
    processor = CodeProcessor(redis_client=redis_client)
    code = "def cached_func(): pass"
    mode = "Ревью Кода"

    with patch('services.code_processor.generate', new_callable=AsyncMock) as mock_gen:
        mock_gen.return_value = "cached response"
        # Первый вызов — сохраняем в кэш
        result1 = await processor.process(code, mode, user_id=1)
        assert result1['success'] is True
        assert 'cached' not in result1  # признак кэша отсутствует
        mock_gen.assert_awaited_once()

    # Второй вызов с тем же кодом — должен взять из кэша
    with patch('services.code_processor.generate', new_callable=AsyncMock) as mock_gen2:
        result2 = await processor.process(code, mode, user_id=2)
        assert result2['success'] is True
        assert result2.get('cached') is True  # пришёл из кэша
        mock_gen2.assert_not_awaited()


@pytest.mark.asyncio
async def test_cache_miss_different_code(redis_client):
    """Разные коды не должны использовать один кэш."""
    processor = CodeProcessor(redis_client=redis_client)
    code1 = "def foo1():\n    return 42"         
    code2 = "def foo2():\n    return 24" 
    mode = "Ревью Кода"

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="resp1") as mock_gen1:
        await processor.process(code1, mode)
        mock_gen1.assert_awaited_once()

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="resp2") as mock_gen2:
        await processor.process(code2, mode)
        mock_gen2.assert_awaited_once()
    key1 = processor._make_cache_key(code1, mode, None)
    key2 = processor._make_cache_key(code2, mode, None)
    assert key1 != key2


@pytest.mark.asyncio
async def test_cache_different_modes(redis_client):
    """Разные режимы для одного кода должны давать разные ключи."""
    processor = CodeProcessor(redis_client=redis_client)
    code = "def foo(): return 42"
    mode1 = "Ревью Кода"
    mode2 = "Объяснить код"

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="review") as mock_gen1:
        await processor.process(code, mode1)
        mock_gen1.assert_awaited_once()

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="explain") as mock_gen2:
        await processor.process(code, mode2)
        mock_gen2.assert_awaited_once()


@pytest.mark.asyncio
async def test_cache_with_action_key(redis_client):
    """Проверка, что action_key влияет на ключ кэша."""
    processor = CodeProcessor(redis_client=redis_client)
    code = "def foo():\n    return 100"
    mode = "Ревью Кода"
    action1 = "check_syntax"
    action2 = "find_bugs"

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="syntax") as mock_gen1:
        await processor.process(code, mode, action_key=action1)
        mock_gen1.assert_awaited_once()

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="bugs") as mock_gen2:
        await processor.process(code, mode, action_key=action2)
        mock_gen2.assert_awaited_once()

@pytest.mark.asyncio
async def test_redis_unavailable(redis_client):
    processor = CodeProcessor(redis_client=None)
    code = "def test_function():\n    return 42\n    print('done')"
    mode = "Ревью Кода"

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="ok") as mock_gen:
        result = await processor.process(code, mode, user_id=1)
        assert result['success'] is True
        mock_gen.assert_awaited_once()


@pytest.mark.asyncio
async def test_cache_ttl_respected(redis_client):
    processor = CodeProcessor(redis_client=redis_client)
    code = "def ttl_test(): return 1"
    mode = "Ревью Кода"
    import asyncio

    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="ttl response") as mock_gen:
        with patch.object(config, 'cache_ttl', 1):
            await processor.process(code, mode, user_id=1)
        mock_gen.assert_awaited_once()
    await asyncio.sleep(1.1)

    # Второй вызов — должен снова вызвать generate
    with patch('services.code_processor.generate', new_callable=AsyncMock, return_value="new response") as mock_gen2:
        result = await processor.process(code, mode, user_id=2)
        assert result['success'] is True
        assert 'cached' not in result
        mock_gen2.assert_awaited_once()