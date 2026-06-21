import re


def should_offer_full_response_download(mode_key: str, action_key: str, button_text: str) -> bool:
    downloadable_action_keys = {
        "add_comments",
        "detailed_comments",
        "documentation",
        "refactor",
        "fix_bugs",
        "rewrite",
        "generate_tests",
        "key_points",
        "function_docs",
    }

    downloadable_mode_keys = {
        "comments",
        "refactor",
        "code_generation",
    }

    if action_key in downloadable_action_keys:
        return True

    if mode_key in downloadable_mode_keys:
        return True

    return False


def escape_markdown_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"([_*\[\]()`>#+\-=|{}.!])", r"\\\1", text)


def build_response_preview(text: str, max_len: int = 700, max_code_lines: int = 20) -> str:
    if not text:
        return "Превью недоступно."

    text = text.strip()
    code_block_re = re.compile(r"```(\w*)\n([\s\S]*?)\n```")
    match = code_block_re.search(text)

    if match:
        language = (match.group(1) or "").strip() or "text"
        code = match.group(2).strip()
    else:
        language = "text"
        code = text

    code_lines = code.splitlines()
    preview_lines = code_lines[:max_code_lines]
    preview_code = "\n".join(preview_lines)

    if len(code_lines) > max_code_lines:
        preview_code += "\n..."

    if len(preview_code) > max_len:
        preview_code = preview_code[:max_len].rstrip()
        last_break = max(preview_code.rfind("\n"), preview_code.rfind(" "))
        if last_break > max_len // 2:
            preview_code = preview_code[:last_break].rstrip()
        preview_code += "\n..."

    # Чтобы не сломать fenced block, если в коде вдруг встретятся ```
    preview_code = preview_code.replace("```", "``\u200b`")

    return f"```{language}\n{preview_code}\n```"


def get_extension_by_language(language: str | None) -> str:
    if not language:
        return "txt"

    mapping = {
        "python": "py",
        "py": "py",
        "javascript": "js",
        "js": "js",
        "typescript": "ts",
        "ts": "ts",
        "java": "java",
        "c": "c",
        "cpp": "cpp",
        "c++": "cpp",
        "csharp": "cs",
        "cs": "cs",
        "go": "go",
        "golang": "go",
        "rust": "rs",
        "php": "php",
        "ruby": "rb",
        "kotlin": "kt",
        "swift": "swift",
        "scala": "scala",
        "r": "r",
        "sql": "sql",
        "html": "html",
        "css": "css",
        "xml": "xml",
        "json": "json",
        "yaml": "yml",
        "yml": "yml",
        "bash": "sh",
        "shell": "sh",
        "sh": "sh",
    }

    return mapping.get(language.lower(), "txt")


def extract_pure_code_from_response(text: str) -> tuple[str | None, str | None]:
    match = re.fullmatch(r"\s*```(\w*)\n([\s\S]*?)\n```\s*", text.strip())
    if not match:
        return None, None

    language = (match.group(1) or "").strip() or None
    code = match.group(2)
    return language, code
