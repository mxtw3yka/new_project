import re

_MD_SPECIAL = ('\\', '*', '_', '`', '[')


def escape_markdown_outside_code_blocks(text: str) -> str:
    if not text:
        return text

    parts = re.split(r'(```[\s\S]*?```)', text)
    result = []

    for i, part in enumerate(parts):
        if part.startswith('```') and part.endswith('```'):
            # Блок кода — не трогаем
            result.append(part)
        else:
            # Обычный текст — экранируем спецсимволы
            result.append(_escape_plain(part))

    return ''.join(result)


def _escape_plain(text: str) -> str:
    for char in _MD_SPECIAL:
        text = text.replace(char, '\\' + char)
    return text
