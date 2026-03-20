from dataclasses import dataclass, field
from typing import Optional, Literal
import json
import re


ContentKind = Literal[
    "empty",
    "code",
    "config",
    "json_data",
    "log",
    "diff",
    "plain_text",
    "mixed",
    "unknown",
]


@dataclass(slots=True)
class DetectionResult:
    kind: ContentKind
    confidence: float
    language_hint: Optional[str] = None
    is_looks_like_code: bool = False
    reasons: list[str] = field(default_factory=list)


@dataclass(slots=True)
class SignalScore:
    score: int
    reasons: list[str] = field(default_factory=list)


class ContentDetector:
    _THRESHOLDS = {
        "diff": 5,
        "log": 5,
        "json_data": 4,
        "config": 4,
        "code": 4,
    }

    _PRIORITY = {
        "diff": 5,
        "log": 4,
        "json_data": 3,
        "config": 2,
        "code": 1,
    }

    _EXT_LANGUAGE_MAP = {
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
        ".cfg": "ini",
        ".conf": "ini",
        ".env": "env",
        ".sql": "sql",
        ".html": "html",
        ".xml": "xml",
        ".md": "markdown",
    }

    _CONFIG_JSON_NAMES = {
        "package.json",
        "tsconfig.json",
        "jsconfig.json",
        "composer.json",
        "appsettings.json",
        "settings.json",
        "config.json",
    }

    _CONFIG_KEYS = {
        "host",
        "port",
        "debug",
        "env",
        "environment",
        "database",
        "db",
        "redis",
        "cache",
        "logging",
        "logger",
        "timeout",
        "api_key",
        "secret",
        "token",
        "services",
        "feature_flags",
        "scripts",
        "dependencies",
        "devdependencies",
    }

    _DATA_KEYS = {
        "data",
        "items",
        "results",
        "rows",
        "records",
        "response",
        "payload",
        "users",
        "messages",
        "events",
        "list",
        "count",
        "total",
        "meta",
    }

    def detect(
        self,
        text: str,
        *,
        filename: str | None = None,
        mime_type: str | None = None,
    ) -> DetectionResult:
        normalized = (text or "").strip()
        if not normalized:
            return DetectionResult(
                kind="empty",
                confidence=1.0,
                language_hint=None,
                is_looks_like_code=False,
                reasons=["empty"],
            )

        scores: dict[str, SignalScore] = {
            "diff": self._score_diff(normalized, filename),
            "log": self._score_log(normalized, filename),
            "json_data": self._score_json_data(normalized, filename),
            "config": self._score_config(normalized, filename),
            "code": self._score_code(normalized, filename),
        }

        candidates = [
            (kind, signal)
            for kind, signal in scores.items()
            if signal.score >= self._THRESHOLDS[kind]
        ]

        if not candidates:
            return DetectionResult(
                kind="plain_text",
                confidence=0.72,
                language_hint=self._detect_language_hint(normalized, filename),
                is_looks_like_code=False,
                reasons=["fallback_plain_text"],
            )

        candidates.sort(
            key=lambda item: (item[1].score, self._PRIORITY[item[0]]),
            reverse=True,
        )
        best_kind, best_signal = candidates[0]
        second_score = candidates[1][1].score if len(candidates) > 1 else None

        return DetectionResult(
            kind=best_kind,
            confidence=self._confidence_from_score(best_signal.score, second_score),
            language_hint=self._detect_language_hint(normalized, filename),
            is_looks_like_code=(best_kind == "code"),
            reasons=best_signal.reasons or [f"{best_kind}_like"],
        )

    def _score_diff(self, text: str, filename: str | None = None) -> SignalScore:
        lines = (text or "").splitlines()
        if not lines:
            return SignalScore(score=0, reasons=[])

        head = lines[:120]
        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        if lower_name.endswith((".diff", ".patch")):
            score += 3
            reasons.append("filename_diff")

        if any(line.startswith("diff --git ") for line in head):
            score += 5
            reasons.append("git_header")

        hunk_hits = sum(1 for line in head if line.startswith("@@"))
        if hunk_hits >= 1:
            score += 3
            reasons.append("hunk_header")

        has_old = any(line.startswith("--- ") for line in head)
        has_new = any(line.startswith("+++ ") for line in head)
        if has_old and has_new:
            score += 3
            reasons.append("old_new_markers")

        if any(line.startswith("index ") for line in head):
            score += 2
            reasons.append("index_header")

        medium_prefixes = (
            "new file mode ",
            "deleted file mode ",
            "old mode ",
            "new mode ",
            "rename from ",
            "rename to ",
            "copy from ",
            "copy to ",
            "similarity index ",
            "dissimilarity index ",
            "Binary files ",
            "\\ No newline at end of file",
        )
        medium_hits = sum(1 for line in head if line.startswith(medium_prefixes))
        if medium_hits >= 1:
            score += 2
            reasons.append("diff_metadata")

        plus = sum(
            1 for line in lines if line.startswith("+") and not line.startswith("+++")
        )
        minus = sum(
            1 for line in lines if line.startswith("-") and not line.startswith("---")
        )

        if plus >= 3:
            score += 1
            reasons.append("added_lines>=3")
        if minus >= 3:
            score += 1
            reasons.append("removed_lines>=3")
        if plus > 0 and minus > 0:
            score += 1
            reasons.append("added_and_removed")

        return SignalScore(score=score, reasons=reasons)

    def _score_log(self, text: str, filename: str | None = None) -> SignalScore:
        normalized = (text or "").strip()
        if not normalized:
            return SignalScore(score=0, reasons=[])

        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return SignalScore(score=0, reasons=[])

        head = lines[:80]
        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        if lower_name.endswith(".log"):
            score += 3
            reasons.append("filename_log")

        timestamp_re = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
        ts_hits = sum(1 for line in head if timestamp_re.search(line))
        if ts_hits >= 2:
            score += 3
            reasons.append("timestamps>=2")
        elif ts_hits == 1:
            score += 1
            reasons.append("timestamp=1")

        level_re = re.compile(r"\b(INFO|ERROR|WARNING|WARN|DEBUG|CRITICAL)\b")
        level_hits = sum(1 for line in head if level_re.search(line))
        if level_hits >= 2:
            score += 3
            reasons.append("levels>=2")
        elif level_hits == 1:
            score += 1
            reasons.append("level=1")

        logger_format_hits = sum(
            1
            for line in head
            if timestamp_re.search(line) and " - " in line and level_re.search(line)
        )
        if logger_format_hits >= 1:
            score += 2
            reasons.append("logger_format")

        if any("Traceback (most recent call last):" in line for line in lines):
            score += 4
            reasons.append("traceback_header")

        py_frame_re = re.compile(r'^\s*File ".*", line \d+')
        py_frame_hits = sum(1 for line in lines if py_frame_re.search(line))
        if py_frame_hits >= 2:
            score += 3
            reasons.append("python_frames>=2")

        if ts_hits >= 1 and level_hits >= 1:
            score += 2
            reasons.append("timestamp_and_level")

        return SignalScore(score=score, reasons=reasons)

    def _score_json_data(self, text: str, filename: str | None = None) -> SignalScore:
        normalized = (text or "").strip()
        if not normalized:
            return SignalScore(score=0, reasons=[])

        if not (normalized.startswith("{") or normalized.startswith("[")):
            return SignalScore(score=0, reasons=[])

        try:
            parsed = json.loads(normalized)
        except Exception:
            return SignalScore(score=0, reasons=[])

        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        base_name = lower_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

        if lower_name.endswith(".json"):
            score += 1
            reasons.append("filename_json")

        if isinstance(parsed, list):
            score += 5
            reasons.append("json_array")
            return SignalScore(score=score, reasons=reasons)

        if not isinstance(parsed, dict):
            return SignalScore(score=0, reasons=[])

        keys = {str(k).lower() for k in parsed.keys()}

        if base_name in self._CONFIG_JSON_NAMES:
            score -= 3
            reasons.append("config_json_filename_penalty")

        data_key_hits = len(keys & self._DATA_KEYS)
        config_key_hits = len(keys & self._CONFIG_KEYS)

        if data_key_hits >= 1:
            score += 4
            reasons.append("data_keys")
        if data_key_hits >= 2:
            score += 1
            reasons.append("data_keys>=2")

        if any(isinstance(v, list) for v in parsed.values()):
            score += 3
            reasons.append("nested_list")
        if any(isinstance(v, dict) for v in parsed.values()):
            score += 2
            reasons.append("nested_object")

        if config_key_hits >= 2:
            score -= 3
            reasons.append("config_keys_penalty")
        elif config_key_hits == 1:
            score -= 1
            reasons.append("single_config_key_penalty")

        if data_key_hits == 0 and config_key_hits == 0 and len(parsed) >= 2:
            score += 2
            reasons.append("generic_structured_json")

        return SignalScore(score=score, reasons=reasons)

    def _score_config(self, text: str, filename: str | None = None) -> SignalScore:
        normalized = (text or "").strip()
        if not normalized:
            return SignalScore(score=0, reasons=[])

        lines = [line.rstrip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return SignalScore(score=0, reasons=[])

        head = lines[:80]
        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        base_name = lower_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

        if base_name == ".env" or base_name.startswith(".env.") or lower_name.endswith(
            (".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf")
        ):
            score += 3
            reasons.append("filename_config")

        if base_name in self._CONFIG_JSON_NAMES:
            score += 3
            reasons.append("filename_config_json")

        if normalized.startswith("{") and normalized.endswith("}"):
            score += 1
            reasons.append("json_braces")

        json_pairs_hits = sum(
            1 for line in head if re.match(r'^\s*"[^"]+"\s*:\s*.+,?$', line)
        )
        if json_pairs_hits >= 2:
            score += 2
            reasons.append("json_pairs>=2")

        json_keys = set()
        for line in head:
            match = re.match(r'^\s*"([^"]+)"\s*:\s*.+,?$', line)
            if match:
                json_keys.add(match.group(1).lower())

        if len(json_keys & self._CONFIG_KEYS) >= 2:
            score += 2
            reasons.append("config_json_keys>=2")

        yaml_hits = sum(
            1 for line in head if re.match(r"^[A-Za-z0-9_.-]+\s*:\s*.+$", line)
        )
        if yaml_hits >= 2:
            score += 2
            reasons.append("yaml_pairs>=2")

        yaml_comment_hits = sum(1 for line in head if line.lstrip().startswith("#"))
        if yaml_hits >= 2 and yaml_comment_hits >= 1:
            score += 1
            reasons.append("yaml_comments")

        if any(re.match(r"^\[[A-Za-z0-9_.-]+\]$", line) for line in head):
            score += 3
            reasons.append("ini_section")

        env_assign_hits = sum(
            1 for line in head if re.match(r"^[A-Za-z0-9_.-]+\s*=\s*.+$", line)
        )
        if env_assign_hits >= 1:
            score += 2
            reasons.append("key_equals_value")

        dotenv_hits = sum(
            1
            for line in head
            if re.match(r"^(export\s+)?[A-Z_][A-Z0-9_]*\s*=\s*.*$", line)
        )
        if dotenv_hits >= 1:
            score += 3
            reasons.append("dotenv_like")
        if dotenv_hits >= 2:
            score += 1
            reasons.append("dotenv_multi")

        code_hits = sum(
            1
            for line in head
            if any(
                token in line
                for token in (
                    "def ",
                    "class ",
                    "return ",
                    "import ",
                    "from ",
                    "function ",
                    "public ",
                    "private ",
                    "=>",
                    "{%",
                    "</",
                )
            )
        )
        if code_hits >= 2:
            score -= 3
            reasons.append("code_penalty")

        return SignalScore(score=score, reasons=reasons)

    def _score_code(self, text: str, filename: str | None = None) -> SignalScore:
        normalized = (text or "").strip()
        if not normalized:
            return SignalScore(score=0, reasons=[])

        lines = [line.rstrip() for line in normalized.splitlines() if line.strip()]
        if not lines:
            return SignalScore(score=0, reasons=[])

        head = lines[:80]
        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        filename_bonus_exts = (
            ".py",
            ".js",
            ".ts",
            ".java",
            ".go",
            ".rs",
            ".cpp",
            ".c",
            ".php",
            ".rb",
            ".cs",
            ".kt",
            ".swift",
            ".sh",
        )
        if lower_name.endswith(filename_bonus_exts):
            score += 3
            reasons.append("filename_code")

        fenced_match = re.search(r"```(\w+)?\n(.+?)\n```", normalized, re.DOTALL)
        if fenced_match:
            score += 4
            reasons.append("fenced_code_block")
            if fenced_match.group(1):
                reasons.append(f"fenced_lang:{fenced_match.group(1).lower()}")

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
            1
            for line in head
            if any(re.search(pattern, line) for pattern in strong_patterns)
        )
        if strong_hits >= 2:
            score += 4
            reasons.append("strong_patterns>=2")
        elif strong_hits == 1:
            score += 3
            reasons.append("strong_pattern=1")

        keyword_re = re.compile(
            r"\b(def|class|return|import|from|if|else|elif|for|while|try|except|catch|await|async|function|const|let|var|public|private|void|print|cout)\b"
        )
        keyword_hits = sum(1 for line in head if keyword_re.search(line))
        if keyword_hits >= 3:
            score += 3
            reasons.append("keywords>=3")
        elif keyword_hits >= 1:
            score += 1
            reasons.append("keywords>=1")

        assignment_hits = sum(1 for line in head if re.search(r"(:=|=>|->|=)", line))
        call_hits = sum(1 for line in head if re.search(r"\w+\s*\(.*\)", line))
        block_hits = sum(
            1 for line in head if any(ch in line for ch in ("{", "}", "[", "]", ";"))
        )

        if assignment_hits >= 1:
            score += 2
            reasons.append("assignments")
        if call_hits >= 1:
            score += 2
            reasons.append("calls")
        if block_hits >= 1:
            score += 1
            reasons.append("block_chars")

        indented_lines = sum(1 for line in head if line.startswith(("    ", "\t")))
        if indented_lines >= 1:
            score += 1
            reasons.append("indentation")

        single_statement_patterns = [
            r"^\s*print\s*\(.+\)\s*$",
            r"^\s*(std::)?cout\s*<<.+;\s*$",
            r"^\s*\w+\s*\(.+\)\s*;\s*$",
            r"^\s*\w+\s*=\s*.+$",
        ]
        single_statement_hits = sum(
            1
            for line in head
            if any(re.search(pattern, line) for pattern in single_statement_patterns)
        )
        if single_statement_hits >= 1:
            score += 3
            reasons.append("single_statement")

        if any(line.startswith("diff --git") for line in head):
            score -= 4
            reasons.append("diff_penalty_git")
        if any(line.startswith("@@") for line in head):
            score -= 3
            reasons.append("diff_penalty_hunk")
        if any(line.startswith("--- ") or line.startswith("+++ ") for line in head):
            score -= 3
            reasons.append("diff_penalty_old_new")

        timestamp_re = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")
        level_re = re.compile(r"\b(INFO|ERROR|WARNING|WARN|DEBUG|CRITICAL)\b")
        log_hits = sum(
            1 for line in head if timestamp_re.search(line) or level_re.search(line)
        )
        if log_hits >= 3:
            score -= 3
            reasons.append("log_penalty")

        key_value_hits = sum(
            1
            for line in head
            if re.match(r"^[A-Za-z0-9_.-]+\s*[:=]\s*.+$", line)
        )
        if key_value_hits >= 3 and strong_hits == 0 and single_statement_hits == 0:
            score -= 2
            reasons.append("config_penalty")

        dotenv_hits = sum(
            1
            for line in head
            if re.match(r"^(export\s+)?[A-Z_][A-Z0-9_]*\s*=\s*.*$", line)
        )
        if dotenv_hits >= 2 and strong_hits == 0:
            score -= 4
            reasons.append("dotenv_penalty_strong")
        elif dotenv_hits >= 1 and strong_hits == 0:
            score -= 2
            reasons.append("dotenv_penalty")

        prose_hits = sum(
            1 for line in head if len(line.split()) >= 7 and not keyword_re.search(line)
        )
        if prose_hits >= 3 and strong_hits == 0 and single_statement_hits == 0:
            score -= 2
            reasons.append("prose_penalty")

        return SignalScore(score=score, reasons=reasons)

    def _confidence_from_score(
        self,
        best_score: int,
        second_score: int | None = None,
    ) -> float:
        base = 0.55
        score_bonus = min(best_score * 0.04, 0.25)
        margin_bonus = 0.0
        if second_score is not None:
            margin_bonus = min(max(best_score - second_score, 0) * 0.03, 0.15)
        return round(min(base + score_bonus + margin_bonus, 0.95), 2)

    def _detect_language_hint(self, text: str, filename: str | None = None) -> str | None:
        if filename:
            lower = filename.lower()
            for ext, lang in self._EXT_LANGUAGE_MAP.items():
                if lower.endswith(ext):
                    return lang

        fenced_lang = self._detect_fenced_language(text)
        if fenced_lang:
            return fenced_lang

        if re.search(r"^\s*def\s+\w+\s*\(", text, re.MULTILINE) or "import " in text:
            return "python"
        if re.search(r"\b(const|let|var|function)\b", text):
            return "javascript"
        if re.search(r"\binterface\b|\btype\b", text):
            return "typescript"
        if "std::cout" in text or "#include" in text:
            return "cpp"
        if re.search(r"^[A-Za-z0-9_.-]+\s*:\s*.+$", text, re.MULTILINE):
            return "yaml"
        if text.strip().startswith("{") or text.strip().startswith("["):
            try:
                json.loads(text)
                return "json"
            except Exception:
                pass
        return None

    def _detect_fenced_language(self, text: str) -> str | None:
        match = re.search(r"```(\w+)\n", text)
        if not match:
            return None
        lang = match.group(1).lower()
        aliases = {
            "py": "python",
            "python": "python",
            "js": "javascript",
            "javascript": "javascript",
            "ts": "typescript",
            "typescript": "typescript",
            "yml": "yaml",
            "yaml": "yaml",
            "sh": "bash",
            "bash": "bash",
        }
        return aliases.get(lang, lang)