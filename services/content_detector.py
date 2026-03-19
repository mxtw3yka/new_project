from dataclasses import dataclass, field
from typing import Optional, Literal
import re

ContentKind = Literal[
    'empty',
    'code',
    'config',
    'log',
    'diff',
    'plain_text',
    'mixed',
    'unknown',
]

@dataclass(slots=True)
class DetectionResult:
    kind: ContentKind
    confidence: float
    language_hint: Optional[str] = None
    is_looks_like_code: bool = False
    reasons: list[str] = field(default_factory=list)

class ContentDetector:
    def detect(
        self,
        text: str,
        *,
        filename: str | None = None,
        mime_type: str | None = None,
    ) -> DetectionResult:
        normalized = (text or '').strip()
        if not normalized:
            return DetectionResult(
                kind='empty',
                confidence=1.0,
                language_hint=None,
                is_looks_like_code=False,
                reasons=['empty'],
            )
        reasons: list[str] = []
        is_diff = self._looks_like_diff(normalized, filename)
        is_log = self._looks_like_log(normalized, filename)
        is_config = self._looks_like_config(normalized, filename)
        is_code = self._looks_like_code(normalized, filename)
        if is_diff:
            return DetectionResult(
                kind="diff",
                confidence=0.9,
                language_hint=self._detect_language_hint(normalized, filename),
                is_looks_like_code=False,
                reasons=["diff_like"],
            )

        if is_log:
            return DetectionResult(
                kind="log",
                confidence=0.82,
                language_hint=self._detect_language_hint(normalized, filename),
                is_looks_like_code=False,
                reasons=["log_like"],
            )

        if is_config:
            return DetectionResult(
                kind="config",
                confidence=0.8,
                language_hint=self._detect_language_hint(normalized, filename),
                is_looks_like_code=False,
                reasons=["config_like"],
            )
        if is_code:
            return DetectionResult(
                kind="code",
                confidence=0.78,
                language_hint=self._detect_language_hint(normalized, filename),
                is_looks_like_code=True,
                reasons=["code_like"],
            )
        return DetectionResult(
            kind="plain_text",
            confidence=0.72,
            language_hint=None,
            is_looks_like_code=False,
            reasons=["fallback_plain_text"],
        )
    def _looks_like_diff(self, text: str, filename: str | None = None) -> bool:
        lines = (text or "").splitlines()
        if not lines:
            return False

        head = lines[:100]
        score = 0

        if filename and filename.lower().endswith((".diff", ".patch")):
            score += 3

        if any(line.startswith("diff --git") for line in head):
            return True  # сразу

        if any(line.startswith("@@") for line in head):
            score += 3

        has_old = any(line.startswith("--- ") for line in head)
        has_new = any(line.startswith("+++ ") for line in head)

        if has_old and has_new:
            score += 3

        if any(line.startswith("index ") for line in head):
            score += 2

        plus = sum(1 for l in lines if l.startswith("+") and not l.startswith('+++'))
        minus = sum(1 for l in lines if l.startswith("-") and not l.startswith('---'))

        if plus >= 3:
            score += 1
        if minus >= 3:
            score += 1
        if plus > 0 and minus > 0:
            score += 1

        return score >= 5
    def _looks_like_log(self, text: str, filename: str | None = None) -> bool:
        normalized = (text or '').strip()
        if not normalized:
            return False
        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return False
        head = lines[:80]
        score = 0
        if filename and filename.lower().endswith('.log'):
            score += 3
        timestamp_re = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
        ts_hits = sum(1 for line in head if timestamp_re.search(line))
        if ts_hits >= 2:
            score += 3
        elif ts_hits == 1:
            score += 1
        level_re = re.compile(r"\b(INFO|ERROR|WARNING|WARN|DEBUG|CRITICAL)\b")
        level_hits = sum(1 for line in head if level_re.search(line))
        if level_hits >= 2:
            score += 3
        elif level_hits == 1:
            score +=1
        if any("Traceback (most recent call last):" in line for line in lines):
            score += 4
        py_frame_re = re.compile(r'^\s*File ".*", line \d+')
        py_frame_hits = sum(1 for line in lines if py_frame_re.search(line))
        if py_frame_hits >= 2:
            score += 3

        if ts_hits >= 1 and level_hits >= 1:
            score += 2

        return score >= 5
    def _looks_like_config(self, text: str, filename: str | None = None) -> bool:
        normalized = (text or '').strip()
        if not normalized:
            return False

        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return False

        head = lines[:80]
        score = 0

        lower_name = (filename or "").lower()
        base_name = lower_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

        if base_name == ".env" or base_name.startswith(".env.") or lower_name.endswith(
            (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf")
        ):
            score += 3

        if normalized.startswith('{') and normalized.endswith('}'):
            score += 3

        json_pairs_hits = sum(1 for line in head if re.match(r'^\s*"[^"]+"\s*:\s*.+,?$', line))
        if json_pairs_hits >= 2 and not any('def' in line or 'function' in line for line in head):
            score += 3

        yaml_hits = sum(1 for line in head if re.match(r"^[A-Za-z0-9_.-]+\s*:\s*.+$", line))
        if yaml_hits >= 2:
            score += 2

        if any(re.match(r"^\[[A-Za-z0-9_.-]+\]$", line) for line in head):
            score += 3

        if any(re.match(r"^[A-Za-z0-9_.-]+\s*=\s*.+$", line) for line in head):
            score += 2

        dotenv_hits = sum(
            1 for line in head
            if re.match(r"^(export\s+)?[A-Z_][A-Z0-9_]*\s*=\s*.*$", line)
        )
        if dotenv_hits >= 1:
            score += 3
        if dotenv_hits >= 2:
            score += 1

        code_hits = sum(1 for line in head if any(token in line for token in (
            "def ", "class ", "return ", "import ", "from ",
            "function ", "public ", "private ", "=>", "{%", "</"
        )))
        if code_hits >= 2:
            score -= 3

        return score >= 4
    
    def _looks_like_code(self, text: str, filename: str | None = None) -> bool:
        normalized = (text or "").strip()
        if not normalized:
            return False

        lines = [line.rstrip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return False

        head = lines[:80]
        score = 0
        threshold = 5

        # filename bonus
        if filename and filename.lower().endswith((
            ".py", ".js", ".ts", ".java", ".go", ".rs", ".cpp", ".c",
            ".php", ".rb", ".cs", ".kt", ".swift", ".sh"
        )):
            score += 3
            threshold = 4

        # strong structural patterns
        strong_patterns = [
            r"^\s*def\s+\w+\s*\(",
            r"^\s*class\s+\w+",
            r"^\s*function\s+\w+\s*\(",
            r"^\s*public\s+class\s+\w+",
            r"^\s*import\s+\w+",
            r"^\s*from\s+[\w.]+\s+import\s+",
            r"^\s*if\s+.+:\s*$",
            r"^\s*for\s+.+:\s*$",
            r"^\s*while\s+.+:\s*$",
            r"^\s*try:\s*$",
        ]
        strong_hits = sum(
            1 for line in head
            if any(re.search(pattern, line) for pattern in strong_patterns)
        )
        if strong_hits >= 2:
            score += 4
        elif strong_hits == 1:
            score += 3

        # keywords
        keyword_re = re.compile(
            r"\b(def|class|return|import|from|if|else|elif|for|while|try|except|catch|await|async|function|const|let|var|public|private|void|print|cout)\b"
        )
        keyword_hits = sum(1 for line in head if keyword_re.search(line))
        if keyword_hits >= 3:
            score += 3
        elif keyword_hits >= 1:
            score += 1

        # operators / calls / punctuation
        assignment_hits = sum(1 for line in head if re.search(r"(:=|=>|->|=)", line))
        call_hits = sum(1 for line in head if re.search(r"\w+\s*\(.*\)", line))
        block_hits = sum(1 for line in head if any(ch in line for ch in ("{", "}", "[", "]", ";")))

        if assignment_hits >= 1:
            score += 2
        if call_hits >= 1:
            score += 2
        if block_hits >= 1:
            score += 1

        # indentation bonus
        indented_lines = sum(1 for line in head if line.startswith(("    ", "\t")))
        if indented_lines >= 1:
            score += 1

        # single-statement executable code
        single_statement_patterns = [
            r"^\s*print\s*\(.+\)\s*$",
            r"^\s*(std::)?cout\s*<<.+;\s*$",
            r"^\s*\w+\s*\(.+\)\s*;\s*$",
            r"^\s*\w+\s*=\s*.+$",
        ]
        single_statement_hits = sum(
            1 for line in head
            if any(re.search(pattern, line) for pattern in single_statement_patterns)
        )
        if single_statement_hits >= 1:
            score += 3

        # anti-diff
        if any(line.startswith("diff --git") for line in head):
            score -= 4
        if any(line.startswith("@@") for line in head):
            score -= 3
        if any(line.startswith("--- ") or line.startswith("+++ ") for line in head):
            score -= 3

        # anti-log
        timestamp_re = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
        level_re = re.compile(r"\b(INFO|ERROR|WARNING|WARN|DEBUG|CRITICAL)\b")
        log_hits = sum(1 for line in head if timestamp_re.search(line) or level_re.search(line))
        if log_hits >= 3:
            score -= 3

        # anti-config
        key_value_hits = sum(
            1 for line in head
            if re.match(r"^[A-Za-z0-9_.-]+\s*[:=]\s*.+$", line)
        )
        if key_value_hits >= 3 and strong_hits == 0 and single_statement_hits == 0:
            score -= 2

        dotenv_hits = sum(1 for line in head if re.match(r"^(export\s+)?[A-Z_][A-Z0-9_]*\s*=\s*.*$", line))

        if dotenv_hits >= 2 and strong_hits == 0:
            score -= 4
        elif dotenv_hits >= 1 and strong_hits == 0:
            score -= 2

        # anti-prose
        prose_hits = sum(
            1 for line in head
            if len(line.split()) >= 7 and not keyword_re.search(line)
        )
        if prose_hits >= 3 and strong_hits == 0 and single_statement_hits == 0:
            score -= 2

        return score >= threshold
    
    def _detect_language_hint(self, text: str, filename: str | None = None) -> str | None:
        if filename:
            lower = filename.lower()
            mapping = {
                ".py": "python",
                ".js": "javascript",
                ".ts": "typescript",
                ".java": "java",
                ".go": "go",
                ".rs": "rust",
                ".cpp": "cpp",
                ".c": "c",
                ".php": "php",
                ".rb": "ruby",
                ".cs": "csharp",
                ".kt": "kotlin",
                ".swift": "swift",
                ".sh": "bash",
                ".json": "json",
                ".yaml": "yaml",
                ".yml": "yaml",
                ".toml": "toml",
                ".ini": "ini",
                ".env": "env",
            }
            for ext, lang in mapping.items():
                if lower.endswith(ext):
                    return lang

        text_lower = text.lower()

        if "def " in text_lower or "import " in text_lower or "print(" in text_lower:
            return "python"
        if "function " in text_lower or "const " in text_lower or "let " in text_lower:
            return "javascript"
        if "public class" in text_lower:
            return "java"
        if text_lower.startswith("{") and text_lower.endswith("}"):
            return "json"

        return None