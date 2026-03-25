import pytest

from utils.splitter import CodeBlock, MessageSplitter


@pytest.fixture
def splitter():
    return MessageSplitter(max_len=200)


def test_extract_code_blocks_single_with_language(splitter):
    text = "before\n```python\nprint('hello')\n```\nafter"
    blocks = splitter._extract_code_blocks(text)

    assert len(blocks) == 1
    assert blocks[0].language == "python"
    assert blocks[0].code == "print('hello')"
    assert blocks[0].line_count == 1


def test_extract_code_blocks_without_language(splitter):
    text = "``` \nprint('hello')\n```".replace("``` \n", "```\n")
    blocks = splitter._extract_code_blocks(text)

    assert len(blocks) == 1
    assert blocks[0].language == ""
    assert blocks[0].code == "print('hello')"


def test_split_message_short_text(splitter):
    text = "short text"
    parts = splitter.split_message(text)

    assert parts == ["short text"]


def test_split_text_only_long_text(splitter):
    text = ("hello world " * 50).strip()
    parts = splitter._split_text_only(text)

    assert len(parts) >= 2
    assert all(len(part) <= splitter.max_len for part in parts)


def test_split_message_without_code_uses_text_only(splitter):
    text = ("plain text " * 100).strip()
    parts = splitter.split_message(text)

    assert len(parts) >= 2
    assert all(len(part) <= splitter.max_len for part in parts)


def test_split_message_with_small_code_block_keeps_block(splitter):
    text = "intro\n```python\nprint('hello')\n```\noutro"
    parts = splitter.split_message(text)

    assert any("```python" in part for part in parts)
    assert any("print('hello')" in part for part in parts)


def test_split_code_block_large_block(splitter):
    code = "\n".join([f"line_{i}" for i in range(100)])
    block = CodeBlock(
        full_text=f"```python\n{code}\n```",
        language="python",
        code=code,
        start_pos=0,
        end_pos=len(code) + 14,
        line_count=100,
    )

    parts = splitter._split_code_block(block)

    assert len(parts) >= 2
    assert all(part.startswith("*Код, часть") for part in parts)
    assert all(len(part) <= splitter.max_len for part in parts)


def test_split_preserving_order_with_text_and_code(splitter):
    text = (
        "before text\n\n"
        "```python\nprint('one')\n```\n\n"
        "middle text\n\n"
        "```js\nconsole.log('two')\n```\n\n"
        "after text"
    )

    blocks = splitter._extract_code_blocks(text)
    parts = splitter._split_preserving_order(text, blocks)

    joined = "\n".join(parts)
    assert "before text" in joined
    assert "middle text" in joined
    assert "after text" in joined
    assert "print('one')" in joined
    assert "console.log('two')" in joined


def test_merge_small_parts(splitter):
    parts = ["a" * 20, "b" * 20, "c" * 20]
    merged = splitter._merge_small_parts(parts, min_length=100)

    assert len(merged) == 1
    assert "a" * 20 in merged[0]
    assert "b" * 20 in merged[0]
    assert "c" * 20 in merged[0]


def test_split_long_paragraph(splitter):
    paragraph = " ".join(["word"] * 200)
    parts = splitter._split_long_paragraph(paragraph)

    assert len(parts) >= 2
    assert all(len(part) <= splitter.max_len for part in parts)


def test_split_message_with_large_code_blocks(splitter):
    code = "\n".join([f"print({i})" for i in range(100)])
    text = f"header\n```python\n{code}\n```\nfooter"

    parts = splitter.split_message(text)

    assert len(parts) >= 2
    assert any("*Код, часть" in part for part in parts)
    assert all(len(part) <= splitter.max_len for part in parts)
