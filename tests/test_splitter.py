import pytest
from utils.splitter import MessageSplitter, CodeBlock

@pytest.fixture
def splitter():
    return MessageSplitter(max_len=4000)

@pytest.fixture
def small_splitter():
    return MessageSplitter(max_len=200)

def test_init(small_splitter):
    assert small_splitter.max_len == 200

def test_init_default():
    splitter = MessageSplitter()
    assert splitter.max_len == 4000

def test_extract_code_blocks_none(splitter):
    text = "Just plain text.\nNo code fences."
    blocks = splitter._extract_code_blocks(text)
    assert blocks == []

def test_extract_code_blocks_single_with_language(splitter):
    text = "Before\n`python\nprint('hello')\n`\nAfter"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1
    block = blocks[0]
    assert block.language == "python"
    assert block.code == "print('hello')"
    assert text[block.start_pos] == '`' 
    assert block.start_pos >= 6
    assert block.line_count == 1
    assert block.is_too_large is False

def test_extract_code_blocks_without_language(splitter):
    text = "```\ndef foo():\n    pass\n```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1
    block = blocks[0]
    assert block.language == ""
    assert block.code == "def foo():\n    pass"

def test_extract_code_blocks_multiple(splitter):
    text = "a```py\n1\n```b```js\n2\n```c"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 2
    assert blocks[0].language == "py"
    assert blocks[0].code == "1"
    assert blocks[1].language == "js"
    assert blocks[1].code == "2"

def test_extract_code_blocks_empty_code(splitter):
    text = "```python\n\n```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].code == ""
    assert blocks[0].line_count == 1

def test_extract_code_blocks_is_too_large(small_splitter):
    code = "\n".join([f"line{i}" for i in range(50)])
    text = f"```python\n{code}\n```"
    blocks = small_splitter._extract_code_blocks(text)
    assert blocks[0].is_too_large is True

def test_code_block_with_spaces_after_language(splitter):
    text = "```python \nprint()\n```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1
    assert blocks[0].language == "python"
    assert blocks[0].code == "print()"

def test_code_block_with_backticks_inside(splitter):
    text = "```py\nprint('`test`')\n```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1
    assert "`test`" in blocks[0].code

def test_code_block_no_trailing_newline(splitter):
    text = "```py\ncode```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 0  # Нет закрывающего \n перед ```

def test_code_block_with_triple_backticks_in_code(splitter):
    text = "```\nSome text with ``` inside\n```"
    blocks = splitter._extract_code_blocks(text)
    assert len(blocks) == 1

def test_split_text_only_short(splitter):
    text = "Short text."
    result = splitter._split_text_only(text)
    assert result == [text]

def test_split_text_only_paragraphs_small(small_splitter):
    text = "Para one.\n\nPara two.\n\nPara three."
    result = small_splitter._split_text_only(text)
    assert len(result) >= 1

def test_split_long_paragraph_with_punctuation(splitter):
    paragraph = "First sentence. Second sentence! Third? Fourth."
    parts = splitter._split_long_paragraph(paragraph)
    assert len(parts) >= 1

def test_split_long_paragraph_forced(small_splitter):
    small_splitter.max_len = 15
    paragraph = "First. Second. Third."
    parts = small_splitter._split_long_paragraph(paragraph)
    assert len(parts) >= 2

def test_split_long_paragraph_no_punctuation(small_splitter):
    small_splitter.max_len = 10
    paragraph = "word " * 20
    parts = small_splitter._split_long_paragraph(paragraph)
    assert len(parts) >= 1

def test_split_text_only_with_long_paragraphs(small_splitter):
    small_splitter.max_len = 30
    text = "Short para.\n\n" + "A. B. C. D. E. F." * 10 + "\n\nLast para."
    result = small_splitter._split_text_only(text)
    assert len(result) > 3


def test_merge_small_parts(splitter):
    parts = ["a", "b", "c" * 1000, "d"]
    merged = splitter._merge_small_parts(parts, min_length=100)
    assert len(merged) >= 2

def test_merge_small_parts_no_merge_too_long(small_splitter):
    small_splitter.max_len = 50
    parts = ["x" * 30, "y" * 30]
    merged = small_splitter._merge_small_parts(parts, min_length=20)
    assert len(merged) >= 1

def test_split_code_block_default(splitter):
    code = "\n".join([f"line{i}" for i in range(150)])
    block = CodeBlock(
        full_text=f"```\n{code}\n```",
        language="",
        code=code,
        start_pos=0,
        end_pos=0,
        line_count=150,
        is_too_large=False
    )
    parts = splitter._split_code_block(block)
    assert len(parts) == 2
    assert "*[Код, часть 1/2]*" in parts[0]
    assert "*[Код, часть 2/2]*" in parts[1]

def test_split_code_block_with_language(splitter):
    block = CodeBlock(
        full_text="```py\nprint('hi')\n```",
        language="py",
        code="print('hi')",
        start_pos=0,
        end_pos=0,
        line_count=1,
        is_too_large=False
    )
    parts = splitter._split_code_block(block)
    assert len(parts) == 1
    assert "```py" in parts[0]

def test_split_code_block_custom_max_lines(splitter):
    code = "\n".join([f"line{i}" for i in range(10)])
    block = CodeBlock(
        full_text=f"```\n{code}\n```",
        language="",
        code=code,
        start_pos=0,
        end_pos=0,
        line_count=10,
        is_too_large=False
    )
    parts = splitter._split_code_block(block, max_lines_per_chunk=3)
    assert len(parts) == 4
    for i, part in enumerate(parts, 1):
        assert f"*[Код, часть {i}/4]*" in part

def test_create_code_download_message(splitter):
    block = CodeBlock(
        full_text="```txt\ncontent\n```",
        language="txt",
        code="content",
        start_pos=0,
        end_pos=0,
        line_count=200,
        is_too_large=True
    )
    msg = splitter._create_code_download_message(block, 2)
    assert "code_block_3_txt.txt" in msg
    assert "200 строк" in msg
    assert "/get_code 3" in msg
    assert "```txt" in msg
    assert "Файл слишком" in msg

def test_create_code_download_message_no_language(splitter):
    block = CodeBlock(
        full_text="```\ncontent\n```",
        language="",
        code="content",
        start_pos=0,
        end_pos=0,
        line_count=5,
        is_too_large=True
    )
    msg = splitter._create_code_download_message(block, 0)
    assert "code_block_1_txt.txt" in msg
    assert "```" in msg

def test_create_code_preview_fewer_lines(splitter):
    block = CodeBlock(
        full_text="```\n1\n2\n3\n```",
        language="",
        code="1\n2\n3",
        start_pos=0,
        end_pos=0,
        line_count=3,
        is_too_large=False
    )
    preview = splitter._create_code_preview(block, lines=5)
    assert preview is None

def test_create_code_preview_more_lines(splitter):
    code_lines = [f"line{i}" for i in range(100)]
    block = CodeBlock(
        full_text=f"```\n{'\n'.join(code_lines)}\n```",
        language="",
        code="\n".join(code_lines),
        start_pos=0,
        end_pos=0,
        line_count=100,
        is_too_large=False
    )
    preview = splitter._create_code_preview(block, lines=50)
    assert preview is not None
    assert "... и ещё" in preview or "... и еще" in preview
    assert "```" in preview

def test_create_code_preview_with_language(splitter):
    code_lines = [f"line{i}" for i in range(200)]
    block = CodeBlock(
        full_text=f"```py\n{'\n'.join(code_lines)}\n```",
        language="py",
        code="\n".join(code_lines),
        start_pos=0,
        end_pos=0,
        line_count=200,
        is_too_large=False
    )
    preview = splitter._create_code_preview(block, lines=30)
    assert "```py" in preview

def test_split_with_code_at_end_no_text(splitter):
    block = CodeBlock(
        full_text="```py\nprint()\n```",
        language="py",
        code="print()",
        start_pos=0,
        end_pos=17,
        line_count=1,
        is_too_large=False
    )
    text = block.full_text
    parts = splitter._split_with_code_at_end(text, [block])
    assert len(parts) >= 1
    assert "```py" in parts[0]

def test_split_with_code_at_end_small_block(splitter):
    block = CodeBlock(
        full_text="```\nsmall\n```",
        language="",
        code="small",
        start_pos=4,
        end_pos=20,
        line_count=1,
        is_too_large=False
    )
    text = "pre\n```\nsmall\n```\npost"
    blocks = [block]
    parts = splitter._split_with_code_at_end(text, blocks)
    assert len(parts) >= 1

def test_split_with_code_at_end_large_block(small_splitter):
    code = "x" * 500
    block = CodeBlock(
        full_text=f"```\n{code}\n```",
        language="",
        code=code,
        start_pos=0,
        end_pos=506,
        line_count=500,
        is_too_large=True
    )
    text = block.full_text
    parts = small_splitter._split_with_code_at_end(text, [block])
    assert len(parts) >= 2
    assert any("Файл слишком" in p for p in parts)

def test_split_preserving_order_no_code(splitter):
    text = "Just text."
    parts = splitter._split_preserving_order(text, [])
    assert parts == splitter._split_text_only(text)

def test_split_preserving_order_small_blocks(splitter):
    text = "A\n`py\n1\n`\nB\n`\n2\n`\nC"
    blocks = splitter._extract_code_blocks(text)
    parts = splitter._split_preserving_order(text, blocks)
    assert len(parts) >= 3
    assert any("py" in p and "`" in p for p in parts)

def test_split_preserving_order_large_block_by_length(splitter):
    code = "x" * 4000
    block = CodeBlock(
        full_text=f"```\n{code}\n```",
        language="",
        code=code,
        start_pos=3,
        end_pos=4011,
        line_count=1,
        is_too_large=True
    )
    text = "pre" + block.full_text + "post"
    parts = splitter._split_preserving_order(text, [block])
    assert len(parts) >= 3
    assert parts[0] == "pre"

def test_split_message_short(splitter):
    text = "Short."
    assert splitter.split_message(text) == [text]

def test_split_message_no_code_long(small_splitter):
    text = "word. " * 1000
    parts = small_splitter.split_message(text)
    assert len(parts) > 1
    assert all(len(p) <= small_splitter.max_len for p in parts)

def test_split_message_with_small_code_blocks(small_splitter):
    code = "\n".join([f"line{i}" for i in range(50)])
    text = f"Text\n```\n{code}\n```\nEnd"
    parts = small_splitter.split_message(text)
    assert len(parts) >= 3
    assert any("```" in p for p in parts)

def test_split_message_with_large_code_blocks(small_splitter):
    code = "\n".join([f"line{i}" for i in range(150)])
    text = f"Start\n```\n{code}\n```\nFinish"
    parts = small_splitter.split_message(text)
    assert any("**[Блок кода" in p for p in parts)

def test_split_message_mixed_sizes(small_splitter):
    small_code = "\n".join([f"small{i}" for i in range(50)])
    large_code = "\n".join([f"large{i}" for i in range(200)])
    text = f"Intro\n```small\n{small_code}\n```\nMiddle\n```large\n{large_code}\n```\nOutro"
    parts = small_splitter.split_message(text)
    assert len(parts) >= 5

def test_split_message_empty_string(splitter):
    assert splitter.split_message("") == [""]

def test_split_message_very_long_text(small_splitter):
    text = "A" * 10000
    parts = small_splitter.split_message(text)
    assert len(parts) > 1
    assert all(len(p) <= small_splitter.max_len for p in parts)

def test_split_message_code_at_start(splitter):
    text = "```py\ncode\n```\nText after"
    parts = splitter.split_message(text)
    assert len(parts) >= 1
    assert "```py" in parts[0]

def test_split_message_code_at_end(splitter):
    text = "Text before\n```py\ncode\n```"
    parts = splitter.split_message(text)
    assert len(parts) >= 1

def test_split_message_multiple_code_blocks(splitter):
    text = "```py\n1\n```\n\n```js\n2\n```\n\n```go\n3\n```"
    parts = splitter.split_message(text)
    assert len(parts) >= 1
    assert text.count("```") <= sum(p.count("```") for p in parts)

def test_split_message_preserves_code_integrity(splitter):
    code = "\n".join([f"line{i}" for i in range(80)])
    text = f"Intro\n```python\n{code}\n```\nOutro"
    parts = splitter.split_message(text)
    code_blocks_in_parts = sum(1 for p in parts if "```python" in p and "line0" in p)
    assert code_blocks_in_parts >= 1

def test_full_pipeline_small_message(splitter):
    text = "Привет! Вот код:\n```python\nprint('hello')\n```"
    parts = splitter.split_message(text)
    assert len(parts) == 1
    assert "print('hello')" in parts[0]

def test_full_pipeline_large_message(small_splitter):
    code = "\n".join([f"line{i}" for i in range(200)])
    text = f"Анализ:\n1. Проблема\n```python\n{code}\n```\n2. Решение"
    parts = small_splitter.split_message(text)
    assert len(parts) > 1
    assert any("Анализ:" in p for p in parts)
    assert any("```python" in p for p in parts)

def test_full_pipeline_with_markdown(splitter):
    text = "**Заголовок**\n\nТекст с _курсивом_\n\n```py\ncode\n```"
    parts = splitter.split_message(text)
    assert len(parts) >= 1
    assert "**Заголовок**" in parts[0]

def test_full_pipeline_nested_code(small_splitter):
    code = "print('`nested`')"
    text = f"```\n{code}\n```"
    parts = small_splitter.split_message(text)
    assert len(parts) >= 1

def test_full_pipeline_unicode_content(splitter):
    text = "Текст с unicode: ñ, é, 中文\n```py\nprint('привет')\n```"
    parts = splitter.split_message(text)
    assert len(parts) >= 1
    assert "中文" in parts[0] or "привет" in parts[0]