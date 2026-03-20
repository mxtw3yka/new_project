import pytest

from services.content_detector import ContentDetector


@pytest.mark.parametrize(
    ("name", "text", "filename", "mime_type", "expected_kind"),
    [
        (
            "docker_compose_yaml",
            "services:\n  web:\n    image: nginx:latest\n    ports:\n      - '8080:80'\n",
            "docker-compose.yml",
            None,
            "config",
        ),
        (
            "api_payload_json",
            '{"payload": {"user": {"id": 1}}, "events": [{"type": "login"}], "total": 1}',
            "response.json",
            None,
            "json_data",
        ),
        (
            "python_traceback",
            "Traceback (most recent call last):\n  File \"bot.py\", line 10, in <module>\n    main()\nRuntimeError: boom\n",
            None,
            None,
            "log",
        ),
        (
            "git_patch",
            "diff --git a/app.py b/app.py\nindex 111..222 100644\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-print('old')\n+print('new')\n",
            None,
            None,
            "diff",
        ),
        (
            "dotenv_env",
            "BOT_TOKEN=secret\nREDIS_HOST=localhost\nREDIS_PORT=6379\n",
            ".env.local",
            None,
            "config",
        ),
        (
            "markdown_fenced_code",
            "Пример:\n```python\ndef run():\n    return True\n```\n",
            "notes.md",
            None,
            "code",
        ),
        (
            "human_note",
            "Сегодня обсуждали UX флоу, надо потом привести подписи кнопок к единому стилю.",
            "notes.txt",
            None,
            "plain_text",
        ),
        (
            "octet_stream_noise",
            "\x00\x01\x02\x03binary\x00\x04",
            "dump.bin",
            "application/octet-stream",
            "unknown",
        ),
    ],
)
def test_content_detector_regression_cases(name, text, filename, mime_type, expected_kind):
    detector = ContentDetector()

    result = detector.detect(text, filename=filename, mime_type=mime_type)

    assert result.kind == expected_kind, name
