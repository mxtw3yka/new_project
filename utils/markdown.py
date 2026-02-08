import re

_MD_SPECIAL = ('\\', '*', '_', '`', '[') #символы которые нужно экранировать


def escape_markdown_outside_code_blocks(text: str) -> str:
    if not text:
        return text

    parts = re.split(r'(```[\s\S]*?```)', text) #разбивка текста с помощью регулярного выражения
    result = []

    for i, part in enumerate(parts): #проходим по всем частям которые получились после разбиения 
        if part.startswith('```') and part.endswith('```'): #проверяем что часть начинает и заканчивается одними и теми же символами
            result.append(part)
        else:
            result.append(_escape_plain(part)) # если не попадает, вызываем функцию экранировния

    return ''.join(result)


def _escape_plain(text: str) -> str:
    for char in _MD_SPECIAL:
        text = text.replace(char, '\\' + char) #экранируем спец символы
    return text
