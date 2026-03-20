import pytest

from services.content_detector import ContentDetector


@pytest.fixture
def detector():
    return ContentDetector()


def test_detect_empty(detector):
    result = detector.detect("   ")

    assert result.kind == "empty"
    assert result.confidence == 1.0
    assert result.is_looks_like_code is False
    assert "empty" in result.reasons


def test_detect_plain_text(detector):
    text = "Это обычный человеческий текст без технической структуры."

    result = detector.detect(text)

    assert result.kind == "plain_text"
    assert result.is_looks_like_code is False


def test_detect_python_code(detector):
    text = "def hello():\n    return 'world'\n"

    result = detector.detect(text, filename="main.py")

    assert result.kind == "code"
    assert result.is_looks_like_code is True
    assert result.language_hint == "python"


def test_detect_single_statement_python_code(detector):
    text = "print('hello world')"

    result = detector.detect(text, filename="main.py")

    assert result.kind == "code"
    assert result.is_looks_like_code is True
    assert result.language_hint == "python"


def test_detect_single_statement_cpp_code(detector):
    text = 'std::cout << "hello world";'

    result = detector.detect(text, filename="main.cpp")

    assert result.kind == "code"
    assert result.is_looks_like_code is True
    assert result.language_hint == "cpp"


def test_detect_json_config(detector):
    text = '{\n  "host": "localhost",\n  "port": 5432\n}'

    result = detector.detect(text, filename="config.json")

    assert result.kind == "config"
    assert result.is_looks_like_code is False
    assert result.language_hint == "json"


def test_detect_log(detector):
    text = (
        "2026-03-17 18:28:14 - bot - INFO - start\n"
        "2026-03-17 18:28:15 - bot - ERROR - failed\n"
    )

    result = detector.detect(text, filename="app.log")

    assert result.kind == "log"
    assert result.is_looks_like_code is False


def test_detect_traceback_as_log(detector):
    text = (
        "Traceback (most recent call last):\n"
        '  File "app.py", line 10, in <module>\n'
        "    main()\n"
        '  File "app.py", line 5, in main\n'
        "    raise ValueError('boom')\n"
        "ValueError: boom\n"
    )

    result = detector.detect(text)

    assert result.kind == "log"
    assert result.is_looks_like_code is False


def test_detect_diff(detector):
    text = (
        "diff --git a/main.py b/main.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/main.py\n"
        "+++ b/main.py\n"
        "@@ -1 +1 @@\n"
        "-print('old')\n"
        "+print('new')\n"
    )

    result = detector.detect(text, filename="changes.diff")

    assert result.kind == "diff"
    assert result.is_looks_like_code is False


def test_plain_text_with_info_words_not_misclassified_as_log(detector):
    text = "Здесь есть слова INFO и ERROR, но это просто обычное описание без структуры логов."

    result = detector.detect(text)

    assert result.kind == "plain_text"

def test_diff_plus_minus_not_confused_with_plain_plus_minus(detector):
    text = "+ плюс один\n- минус один\nобычный текст"

    result = detector.detect(text)

    assert result.kind != "diff"


def test_code_not_confused_with_config(detector):
    text = "x = 5 + 3"

    result = detector.detect(text, filename="main.py")

    assert result.kind == "code"


def test_detect_yaml_config_with_comments(detector):
    text = (
        "# app config\n"
        "host: localhost\n"
        "port: 5432\n"
        "debug: true\n"
    )

    result = detector.detect(text, filename="config.yaml")

    assert result.kind == "config"
    assert result.is_looks_like_code is False
    assert result.language_hint == "yaml"


def test_detect_dotenv_config(detector):
    text = (
        "DEBUG=true\n"
        "SECRET_KEY=abc123\n"
        "DATABASE_URL=postgres://localhost/db\n"
    )

    result = detector.detect(text, filename=".env")

    assert result.kind == "config"
    assert result.is_looks_like_code is False
    assert result.language_hint == "env"


def test_detect_markdown_with_fenced_python_code_as_code(detector):
    text = (
        "Ниже пример функции:\n\n"
        "```python\n"
        "def hello():\n"
        "    return 'world'\n"
        "```\n"
    )

    result = detector.detect(text)

    assert result.kind == "code"
    assert result.is_looks_like_code is True
    assert result.language_hint == "python"


def test_detect_log_has_priority_over_embedded_code(detector):
    text = (
        "2026-03-20 12:00:01 - bot - INFO - start\n"
        "2026-03-20 12:00:02 - bot - ERROR - failed\n"
        "def recover():\n"
        "    return True\n"
    )

    result = detector.detect(text, filename="runtime.log")

    assert result.kind == "log"
    assert result.is_looks_like_code is False
    assert result.language_hint == "python"


def test_detect_diff_by_scoring_without_diff_git_header(detector):
    text = (
        "--- a/main.py\n"
        "+++ b/main.py\n"
        "@@ -1,3 +1,3 @@\n"
        "-print('old')\n"
        "+print('new')\n"
        "-x = 1\n"
        "+x = 2\n"
    )

    result = detector.detect(text)

    assert result.kind == "diff"
    assert result.is_looks_like_code is False


def test_plain_python_filename_without_code_not_misclassified(detector):
    text = "Это просто заметки по задаче, а не исходный код."

    result = detector.detect(text, filename="notes.py")

    assert result.kind == "plain_text"
    assert result.is_looks_like_code is False


def test_config_not_confused_with_code_when_contains_equals(detector):
    text = (
        "HOST=localhost\n"
        "PORT=5432\n"
        "DEBUG=false\n"
    )

    result = detector.detect(text, filename=".env.local")

    assert result.kind == "config"
    assert result.is_looks_like_code is False


def test_log_words_without_structure_not_misclassified_even_with_filename(detector):
    text = (
        "INFO и ERROR встречаются в этом описании,\n"
        "но это обычный текст без таймстемпов и структуры журналов."
    )

    result = detector.detect(text, filename="notes.txt")

    assert result.kind == "plain_text"
    assert result.is_looks_like_code is False

def test_detect_json_payload_as_json_data(detector):
    text = """
    {
      "data": [{"id": 1, "name": "Alice"}],
      "total": 1
    }
    """

    result = detector.detect(text, filename="response.json")

    assert result.kind == "json_data"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "data_keys" in result.reasons


def test_detect_json_array_as_json_data(detector):
    text = """
    [
      {"id": 1, "name": "Alice"},
      {"id": 2, "name": "Bob"}
    ]
    """

    result = detector.detect(text, filename="users.json")

    assert result.kind == "json_data"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "json_array" in result.reasons


def test_detect_generic_structured_json_as_json_data(detector):
    text = """
    {
      "items": [
        {"sku": "A-1", "qty": 2},
        {"sku": "B-2", "qty": 1}
      ],
      "meta": {
        "page": 1
      }
    }
    """

    result = detector.detect(text, filename="payload.json")

    assert result.kind == "json_data"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "nested_list" in result.reasons or "nested_object" in result.reasons


def test_detect_config_json_stays_config(detector):
    text = """
    {
      "host": "localhost",
      "port": 5432,
      "debug": true
    }
    """

    result = detector.detect(text, filename="config.json")

    assert result.kind == "config"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "filename_config_json" in result.reasons or "config_json_keys>=2" in result.reasons


def test_detect_package_json_stays_config(detector):
    text = """
    {
      "name": "my-app",
      "version": "1.0.0",
      "scripts": {
        "start": "node index.js"
      },
      "dependencies": {
        "fastapi": "^1.0.0"
      }
    }
    """

    result = detector.detect(text, filename="package.json")

    assert result.kind == "config"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "filename_config_json" in result.reasons


def test_detect_json_data_not_misclassified_as_config_by_extension_only(detector):
    text = """
    {
      "response": {
        "status": "ok"
      },
      "records": [
        {"id": 1},
        {"id": 2}
      ]
    }
    """

    result = detector.detect(text, filename="result.json")

    assert result.kind == "json_data"
    assert result.language_hint == "json"
    assert result.is_looks_like_code is False
    assert "filename_json" in result.reasons


def test_detect_non_json_text_not_classified_as_json_data(detector):
    text = """
    {
      это невалидный json,
      потому что ключи без кавычек
    }
    """

    result = detector.detect(text, filename="broken.json")

    assert result.kind != "json_data"