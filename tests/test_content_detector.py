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