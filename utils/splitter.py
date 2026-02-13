import re
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass

@dataclass
class CodeBlock:
    full_text: str
    language: str
    code: str
    start_pos: int
    end_pos: int
    line_count: int
    is_too_large: bool = False

class MessageSplitter:
    def __init__(self, max_len: int = 4000):
        self.max_len = max_len
        self.code_block_regex = re.compile(r'```(\w+)?\s*\n([\s\S]*?)\n```')
    
    def split_message(self, text: str) -> List[str]:
        if len(text) <= self.max_len:
            return [text]
        code_blocks = self._extract_code_blocks(text)

        if not code_blocks:
            return self._split_text_only(text)
        
        has_large_blocks = any(block.line_count > 100 for block in code_blocks)

        if has_large_blocks:
            return self._split_with_code_at_end(text, code_blocks)
        else:
            return self._split_preserving_order(text, code_blocks)

    def _extract_code_blocks(self, text: str) -> List[CodeBlock]:
        blocks = []

        for match in self.code_block_regex.finditer(text):
            language = match.group(1) or ''
            code = match.group(2)
            full_text = match.group(0)

            line_count = code.count('\n') + 1

            block = CodeBlock(
                full_text=full_text, 
                language=language,
                code=code,
                start_pos=match.start(),
                end_pos=match.end(),
                line_count=line_count,
                is_too_large=len(full_text) > self.max_len - 200
            )
            blocks.append(block)
        return blocks
    
    def _split_text_only(self, text: str) -> List[str]:
        if len(text) <= self.max_len:
            return [text]
        
        parts = []

        paragraphs = text.split('\n\n')
        for paragraph in paragraphs:
            if len(paragraph) <= self.max_len:
                parts.append(paragraph)
            else:
                paragraph_parts = self._split_long_paragraph(paragraph)
                parts.extend(paragraph_parts)

        return self._merge_small_parts(parts)

    def _split_with_code_at_end(self, text: str, code_blocks: List[CodeBlock]) -> List[str]:
        parts = []
        clean_text = text
        offset = 0
        for i, block in enumerate(code_blocks):
            if block.is_too_large:
                placeholder = f'\n**[Блок кода {i+1}: {block.language or 'code'}, {block.line_count} строк]**\n'
                clean_text = (
                    clean_text[:block.start_pos] +
                    placeholder +
                    clean_text[block.end_pos:]
                    )
                offset += len(placeholder) - len(block.full_text)
            if clean_text.strip():
                text_parts = self._split_text_only(clean_text)
                parts.extend(text_parts)
            for i, block in enumerate(code_blocks):
                if block.is_too_large:
                    code_header = f'**Блок кода {i+1}: {block.language or 'code'} ({block.line_count} строк)**\n\n'
                    parts.append(code_header + self._create_code_download_message(block, i))
                    preview = self._create_code_preview(block)
                    if preview:
                        parts.append(preview)
                    else:
                        full_code_message = code_header + block.full_text
                        if len(full_code_message) <= self.max_len:
                            parts.append(full_code_message)
                        else:
                            code_parts = self._split_code_block(block)
                            parts.append(code_header)
                            parts.extend(code_parts)
        return parts
    def _create_code_download_message(self, block: CodeBlock, index: int) -> str:
        file_name = f'code_block_{index+1}_{block.language or "txt"}.txt'
        return (
            f"```{block.language or ''}\n"
            f'# Файл слишком для отображения ({block.line_count} строк)\n'
            f'# Полный код сохранен в: {file_name}\n'
            f'# Для продолжения работы используйте команду /upload\n'
            f'```\n\n'
            f'*Чтобы получить полный файл, воспользуйтесь командой:*\n'
            f'/get_code {index+1}'
        )
    def _create_code_preview(self, block: CodeBlock, lines: int = 50) -> str:
        lines_list = block.code.split('\n')[:lines]
        preview_code = '\n'.join(lines_list)

        if len(lines_list) < block.line_count:
            preview_code += f'\n\n#... и еще {block.line_count - len(lines_list)} строк'
            if block.language:
                return f'```{block.language}\n{preview_code}\n```'
            return f'```\n{preview_code}\n```'
        
    def _split_code_block(self, block: CodeBlock, max_lines_per_chunk: int = 100) -> List[str]:
        parts = []
        lines = block.code.split('\n')
        total_parts = (len(lines) + max_lines_per_chunk - 1) // max_lines_per_chunk

        for i in range(0, len(lines), max_lines_per_chunk):
            chunk_lines = lines[i:i + max_lines_per_chunk]
            chunk_code = '\n'.join(chunk_lines)

            parts_num = i // max_lines_per_chunk + 1
            header = f'*[Код, часть {parts_num}/{total_parts}]*\n'
            if block.language:
                code_part = f'{header}```{block.language}\n{chunk_code}\n```'
            else:
                code_part = f'{header}```\n{chunk_code}\n```'
            parts.append(code_part)
        return parts
    def _split_preserving_order(self, text: str, code_blocks: List[CodeBlock]) -> List[str]:
        code_blocks.sort(key=lambda x: x.start_pos)
        parts = []
        current_pos = 0

        for block in code_blocks:
            text_before = text[current_pos:block.start_pos]
            if text_before.strip():
                text_parts = self._split_text_only(text_before)
                parts.extend(text_parts)
            if block.is_too_large:
                code_parts = self._split_code_block(block)
                parts.extend(code_parts)
            else:
                parts.append(block.full_text)
            current_pos = block.end_pos
        text_after = text[current_pos:]
        if text_after.strip():
            text_parts = self._split_text_only(text_after)
            parts.extend(text_parts)
        
        return parts
    
    def _split_long_paragraph(self, paragraph: str) -> List[str]:
        sentences = re.split(r'(?<=[.!?])\s+', paragraph)
        parts = []
        current_part = ''

        for sentence in sentences:
            if len(current_part) + len(sentence) + 1 <= self.max_len:
                current_part += (' ' + sentence if current_part else sentence)
            else:
                if current_part:
                    parts.append(current_part)
                current_part = sentence
        if current_part:
            parts.append(current_part)
        return parts
    def _merge_small_parts(self, parts: List[str], min_length: int = 1000) -> List[str]:
        if not parts:
            return []
        
        merged = []
        current = parts[0]

        for part in parts[1:]:
            if len(current) + len(part) + 2 <= self.max_len and len(current) < min_length:
                current += '\n\n' + part
            else:
                merged.append(current)
                current = part
        merged.append(current)
        return merged