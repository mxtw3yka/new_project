import re
from dataclasses import dataclass


@dataclass
class CodeBlock:
    full_text: str
    language: str
    code: str
    start_pos: int
    end_pos: int
    line_count: int


class MessageSplitter:
    def __init__(self, max_len: int = 4000):
        self.max_len = max_len
        self.code_block_regex = re.compile(r"```(\w*)\s*\n([\s\S]*?)\n```")

    def split_message(self, text: str) -> list[str]:
        if len(text) <= self.max_len:
            return [text]

        code_blocks = self._extract_code_blocks(text)
        if not code_blocks:
            return self._split_text_only(text)

        return self._split_preserving_order(text, code_blocks)

    def _extract_code_blocks(self, text: str) -> list[CodeBlock]:
        blocks = []
        for match in self.code_block_regex.finditer(text):
            language = match.group(1) or ""
            code = match.group(2)
            full_text = match.group(0)

            blocks.append(
                CodeBlock(
                    full_text=full_text,
                    language=language.strip(),
                    code=code,
                    start_pos=match.start(),
                    end_pos=match.end(),
                    line_count=code.count("\n") + 1,
                )
            )

        return blocks

    def _split_text_only(self, text: str) -> list[str]:
        if len(text) <= self.max_len:
            return [text]

        parts = []
        paragraphs = text.split("\n\n")

        for paragraph in paragraphs:
            if len(paragraph) <= self.max_len:
                parts.append(paragraph)
            else:
                parts.extend(self._split_long_paragraph(paragraph))

        return self._merge_small_parts(parts)

    def _split_preserving_order(self, text: str, code_blocks: list[CodeBlock]) -> list[str]:
        code_blocks.sort(key=lambda x: x.start_pos)
        parts = []
        current_pos = 0

        for block in code_blocks:
            text_before = text[current_pos : block.start_pos]
            if text_before.strip():
                parts.extend(self._split_text_only(text_before))

            if len(block.full_text) <= self.max_len:
                parts.append(block.full_text)
            else:
                parts.extend(self._split_code_block(block))

            current_pos = block.end_pos

        text_after = text[current_pos:]
        if text_after.strip():
            parts.extend(self._split_text_only(text_after))

        return parts

    def _split_code_block(self, block: CodeBlock) -> list[str]:
        parts = []
        lines = block.code.split("\n")

        language_prefix = f"```{block.language}\n" if block.language else "```\n"
        code_suffix = "\n```"

        current_lines: list[str] = []
        part_num = 1

        for line in lines:
            tentative_lines = current_lines + [line]
            tentative_code = "\n".join(tentative_lines)
            tentative_text = f"{language_prefix}{tentative_code}{code_suffix}"

            header = f"*Код, часть {part_num}*\n"
            if len(header) + len(tentative_text) <= self.max_len:
                current_lines.append(line)
            else:
                if current_lines:
                    chunk_code = "\n".join(current_lines)
                    chunk_text = f"{language_prefix}{chunk_code}{code_suffix}"
                    parts.append(f"*Код, часть {part_num}*\n{chunk_text}")
                    part_num += 1
                    current_lines = [line]
                else:
                    max_line_len = (
                        self.max_len - len(header) - len(language_prefix) - len(code_suffix) - 20
                    )
                    for i in range(0, len(line), max_line_len):
                        chunk = line[i : i + max_line_len]
                        chunk_text = f"{language_prefix}{chunk}{code_suffix}"
                        parts.append(f"*Код, часть {part_num}*\n{chunk_text}")
                        part_num += 1
                    current_lines = []

        if current_lines:
            chunk_code = "\n".join(current_lines)
            chunk_text = f"{language_prefix}{chunk_code}{code_suffix}"
            parts.append(f"*Код, часть {part_num}*\n{chunk_text}")

        total_parts = len(parts)
        normalized_parts = []

        for idx, part in enumerate(parts, start=1):
            first_newline = part.find("\n")
            body = part[first_newline + 1 :] if first_newline != -1 else part
            normalized_parts.append(f"*Код, часть {idx}/{total_parts}*\n{body}")

        return normalized_parts

    def _split_long_paragraph(self, paragraph: str) -> list[str]:
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        if len(sentences) == 1 and len(paragraph) > self.max_len:
            sentences = paragraph.split(" ")

        parts = []
        current_part = ""

        for sentence in sentences:
            candidate = f"{current_part} {sentence}".strip() if current_part else sentence
            if len(candidate) <= self.max_len:
                current_part = candidate
            else:
                if current_part:
                    parts.append(current_part)
                current_part = sentence

                if len(current_part) > self.max_len:
                    for i in range(0, len(current_part), self.max_len):
                        parts.append(current_part[i : i + self.max_len])
                    current_part = ""

        if current_part:
            parts.append(current_part)

        return parts

    def _merge_small_parts(self, parts: list[str], min_length: int = 1000) -> list[str]:
        if not parts:
            return []

        merged = []
        current = parts[0]

        for part in parts[1:]:
            if len(current) + len(part) + 2 <= self.max_len and len(current) < min_length:
                current += "\n\n" + part
            else:
                merged.append(current)
                current = part

        merged.append(current)
        return merged
