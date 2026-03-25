from pathlib import Path


class LanguageDetectionService:
    EXTENSION_LANGUAGE_MAP = {
        "py": "Python",
        "js": "JavaScript",
        "ts": "TypeScript",
        "tsx": "TypeScript",
        "jsx": "JavaScript",
        "java": "Java",
        "kt": "Kotlin",
        "kts": "Kotlin",
        "go": "Go",
        "rs": "Rust",
        "cpp": "C++",
        "c": "C",
        "h": "C/C++",
        "hpp": "C++",
        "cs": "C#",
        "php": "PHP",
        "rb": "Ruby",
        "swift": "Swift",
        "scala": "Scala",
        "sql": "SQL",
        "sh": "Bash",
        "bash": "Bash",
        "zsh": "Zsh",
        "ps1": "PowerShell",
        "yaml": "YAML",
        "yml": "YAML",
        "json": "JSON",
        "json5": "JSON",
        "toml": "TOML",
        "ini": "INI",
        "cfg": "Config",
        "conf": "Config",
        "env": "Env",
        "xml": "XML",
        "html": "HTML",
        "css": "CSS",
        "scss": "SCSS",
        "md": "Markdown",
        "log": "Log",
        "diff": "Diff",
        "patch": "Diff",
    }

    SPECIAL_FILENAME_MAP = {
        "dockerfile": "Dockerfile",
        ".env": "Env",
        "makefile": "Makefile",
        "procfile": "Procfile",
    }

    def detect(self, text: str, filename: str | None = None) -> str:
        filename_language = self._detect_from_filename(filename)
        if filename_language:
            return filename_language

        code_lower = (text or "").lower()

        if "#include" in code_lower or "std::" in code_lower or "int main" in code_lower:
            return "C++"

        if "<?php" in code_lower or "<?" in code_lower:
            return "PHP"

        if "def " in code_lower or "import " in code_lower or "print(" in code_lower:
            return "Python"

        if "function " in code_lower or "const " in code_lower or "let " in code_lower:
            return "JavaScript"

        if "public class" in code_lower or "void " in code_lower:
            return "Java"

        if "select " in code_lower and " from " in code_lower:
            return "SQL"

        if "apiVersion:" in code_lower or "version:" in code_lower:
            return "YAML"

        return "text"

    def _detect_from_filename(self, filename: str | None) -> str | None:
        lowered = (filename or "").strip().lower()
        if not lowered:
            return None

        base_name = Path(lowered).name
        if base_name in self.SPECIAL_FILENAME_MAP:
            return self.SPECIAL_FILENAME_MAP[base_name]

        ext = Path(lowered).suffix.lstrip(".")
        if not ext:
            return None

        return self.EXTENSION_LANGUAGE_MAP.get(ext)
