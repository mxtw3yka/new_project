import pytest
from utils.markdown import escape_markdown_outside_code_blocks


def test_preserves_code_blocks():
    text = "Текст с *жирным*\n```python\nx = 1\n```\nконец"
    result = escape_markdown_outside_code_blocks(text)
    assert "```python\nx = 1\n```" in result
    assert "*" in result
    assert "\\*" in result or "*" in result


def test_escapes_plain_text():
    text = "Цена 100*200 и foo_bar"
    result = escape_markdown_outside_code_blocks(text)
    assert "\\*" in result
    assert "\\_" in result


def test_empty_string():
    assert escape_markdown_outside_code_blocks("") == ""


def test_only_code_block():
    text = "```\ncode\n```"
    assert escape_markdown_outside_code_blocks(text) == text
