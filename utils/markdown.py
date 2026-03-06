import re

MD_SPECIAL = ('_', '*', '`', '[', ']', '(', ')', '~', '>', '#', '+', '-', '=', '|', '{', '}', '.')

def escape_markdown_outside_code_blocks(text: str) -> str:
    if not text:
        return text
    
    parts = re.split(r'(`[\s\S]*?`)', text)
    result = []
    
    for part in parts:
        if part.startswith('`') and part.endswith('`'):
            result.append(part)  
        else:
            result.append(_escape_plain(part))
    
    return ''.join(result)

def _escape_plain(text: str) -> str:
    text = re.sub(r'\*\*(.+?)\*\*', r'@@BOLD\1@@', text)
    text = re.sub(r'__(.+?)__', r'@@UNDER\1@@', text)
    
    text = text.replace('*', '\*')
    text = text.replace('_', '\_')
    
    text = text.replace('@@BOLD', '**').replace('@@', '**')
    text = text.replace('@@UNDER', '__').replace('@@', '__')
    
    return text

def validate_markdown_pairs(text: str) -> str:
    if not text:
        return text
    
    code_blocks = []
    
    def replace_code(match):
        placeholder = f'%%CB{len(code_blocks)}%%'
        code_blocks.append(match.group(0))
        return placeholder
    text = re.sub(r'`[\s\S]*?`', replace_code, text)
    
    text = text.replace('**', '%%B%%')
    text = text.replace('__', '%%U%%')
    
    text = text.replace('_', '\_')
    text = text.replace('*', '\*')
    
    text = text.replace('%%B%%', '**')
    text = text.replace('%%U%%', '__')
    
    for i, block in enumerate(code_blocks):
        text = text.replace(f'%%CB{i}%%', block)
    
    if text.count('`') % 2 != 0:
        text += '\n`'
    
    return text