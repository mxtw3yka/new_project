from dataclasses import dataclass, field
from typing import Any, Literal, Optional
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
    "unknown",
]


@dataclass(slots=True)
class DetectionResult:
    kind: ContentKind
    confidence: float
    language_hint: Optional[str] = None
    is_looks_like_code: bool = False
    reasons: list[str] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class SignalScore:
    score: int
    reasons: list[str] = field(default_factory=list)

    def add(self, points: int, reason: str) -> None:
        if points:
            self.score += points
            self.reasons.append(reason)


class ContentDetector:
    MAX_DETECT_CHARS = 20_000
    MAX_DETECT_LINES = 120
    MAX_JSON_PARSE_CHARS = 12_000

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

    _MIME_LANGUAGE_HINTS = {
        "application/json": "json",
        "text/x-python": "python",
        "application/x-python-code": "python",
        "text/javascript": "javascript",
        "application/javascript": "javascript",
        "text/typescript": "typescript",
        "application/typescript": "typescript",
        "text/x-diff": "diff",
        "application/x-patch": "diff",
        "text/x-log": "log",
        "application/xml": "xml",
        "text/xml": "xml",
        "text/yaml": "yaml",
        "application/yaml": "yaml",
        "text/x-shellscript": "bash",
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
        raw = text or ""
        normalized = raw.strip()
        if not normalized:
            return DetectionResult(
                kind="empty",
                confidence=1.0,
                language_hint=None,
                is_looks_like_code=False,
                reasons=["empty"],
                scores={},
            )

        limited = self._limit_text(normalized)
        language_hint = self._detect_language_hint(limited, filename, mime_type)

        unknown_signal = self._score_unknown(limited, filename, mime_type)
        if unknown_signal.score >= 5:
            return DetectionResult(
                kind="unknown",
                confidence=0.9,
                language_hint=language_hint,
                is_looks_like_code=False,
                reasons=unknown_signal.reasons or ["unknown_like"],
                scores={"unknown": unknown_signal.score},
            )

        scores: dict[str, SignalScore] = {
            "diff": self._score_diff(limited, filename),
            "log": self._score_log(limited, filename),
            "json_data": self._score_json_data(limited, filename),
            "config": self._score_config(limited, filename),
            "code": self._score_code(limited, filename),
        }

        self._apply_mime_boosts(scores, mime_type)
        self._resolve_json_family(limited, filename, scores)

        score_map = {kind: signal.score for kind, signal in scores.items()}
        candidates = [
            (kind, signal)
            for kind, signal in scores.items()
            if signal.score >= self._THRESHOLDS[kind]
        ]

        if not candidates:
            return DetectionResult(
                kind="plain_text",
                confidence=0.72,
                language_hint=language_hint,
                is_looks_like_code=False,
                reasons=["fallback_plain_text"],
                scores=score_map,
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
            language_hint=language_hint,
            is_looks_like_code=(best_kind == "code"),
            reasons=best_signal.reasons or [f"{best_kind}_like"],
            scores=score_map,
        )

    def _limit_text(self, text: str) -> str:
        if len(text) <= self.MAX_DETECT_CHARS:
            return text
        lines = text.splitlines()[: self.MAX_DETECT_LINES]
        clipped = "\n".join(lines)
        return clipped[: self.MAX_DETECT_CHARS]

    def _normalize_filename(self, filename: str | None) -> str:
        lower_name = (filename or "").lower()
        return lower_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]

    def _normalize_mime_type(self, mime_type: str | None) -> str:
        return (mime_type or "").split(";", 1)[0].strip().lower()

    def _score_unknown(
        self,
        text: str,
        filename: str | None = None,
        mime_type: str | None = None,
    ) -> SignalScore:
        sample = text[: self.MAX_DETECT_CHARS]
        score = 0
        reasons: list[str] = []

        if "\x00" in sample:
            score += 8
            reasons.append("null_byte")

        if not sample:
            return SignalScore(score=score, reasons=reasons)

        non_printable = sum(
            1 for ch in sample if not (ch.isprintable() or ch in "\n\r\t")
        )
        non_printable_ratio = non_printable / len(sample)
        if non_printable_ratio >= 0.12:
            score += 6
            reasons.append("non_printable_ratio_high")

        if len(sample) >= 512:
            whitespace_ratio = sum(1 for ch in sample if ch.isspace()) / len(sample)
            alnum_ratio = sum(1 for ch in sample if ch.isalnum()) / len(sample)
            if whitespace_ratio < 0.01 and alnum_ratio < 0.35 and "\n" not in sample:
                score += 5
                reasons.append("dense_noise_blob")

        mime = self._normalize_mime_type(mime_type)
        if mime.startswith("application/octet-stream"):
            score += 3
            reasons.append("mime_octet_stream")

        return SignalScore(score=score, reasons=reasons)

    def _apply_mime_boosts(
        self,
        scores: dict[str, SignalScore],
        mime_type: str | None,
    ) -> None:
        mime = self._normalize_mime_type(mime_type)
        if not mime:
            return

        if mime in {"text/x-diff", "application/x-patch"}:
            scores["diff"].add(4, "mime_diff")
        elif mime in {"text/x-log", "application/x-log"}:
            scores["log"].add(3, "mime_log")
        elif mime == "application/json":
            scores["json_data"].add(2, "mime_json")
            scores["config"].add(1, "mime_json")
        elif mime in {
            "text/x-python",
            "application/x-python-code",
            "text/javascript",
            "application/javascript",
            "text/typescript",
            "application/typescript",
            "text/x-shellscript",
        }:
            scores["code"].add(2, "mime_code")

    def _try_parse_json(self, text: str) -> Any | None:
        normalized = (text or "").strip()
        if not normalized:
            return None
        if len(normalized) > self.MAX_JSON_PARSE_CHARS:
            return None
        if not (normalized.startswith("{") or normalized.startswith("[")):
            return None
        try:
            return json.loads(normalized)
        except Exception:
            return None

    def _resolve_json_family(
        self,
        text: str,
        filename: str | None,
        scores: dict[str, SignalScore],
    ) -> None:
        parsed = self._try_parse_json(text)
        if parsed is None:
            return

        config_signal = scores["config"]
        json_signal = scores["json_data"]
        base_name = self._normalize_filename(filename)

        if isinstance(parsed, list):
            json_signal.add(2, "json_family_array_prefer_data")
            return

        if not isinstance(parsed, dict):
            return

        keys = {str(k).lower() for k in parsed.keys()}
        data_key_hits = len(keys & self._DATA_KEYS)
        config_key_hits = len(keys & self._CONFIG_KEYS)
        has_list_value = any(isinstance(v, list) for v in parsed.values())
        has_dict_value = any(isinstance(v, dict) for v in parsed.values())

        if base_name in self._CONFIG_JSON_NAMES:
            config_signal.add(2, "json_family_filename_config")
            return

        if data_key_hits >= 1 and (has_list_value or has_dict_value):
            json_signal.add(2, "json_family_data_prefer")
            return

        if data_key_hits > config_key_hits:
            json_signal.add(1, "json_family_data_keys_prefer")
        elif config_key_hits > data_key_hits:
            config_signal.add(1, "json_family_config_keys_prefer")

    def _score_diff(self, text: str, filename: str | None = None) -> SignalScore:
        lines = (text or "").splitlines()
        if not lines:
            return SignalScore(score=0, reasons=[])

        head = lines[: self.MAX_DETECT_LINES]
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
        elif py_frame_hits == 1:
            score += 1
            reasons.append("python_frame=1")

        if ts_hits >= 1 and level_hits >= 1:
            score += 2
            reasons.append("timestamp_and_level")

        return SignalScore(score=score, reasons=reasons)

    def _score_json_data(self, text: str, filename: str | None = None) -> SignalScore:
        parsed = self._try_parse_json(text)
        if parsed is None:
            return SignalScore(score=0, reasons=[])

        score = 0
        reasons: list[str] = []

        lower_name = (filename or "").lower()
        base_name = self._normalize_filename(filename)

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
        base_name = self._normalize_filename(filename)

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
            1 for line in head if re.match(r"^\s*[A-Za-z0-9_.-]+\s*:\s*.*$", line)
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
            ".sql",
            ".html",
            ".xml",
        )
        if lower_name.endswith(filename_bonus_exts):
            score += 2
            reasons.append("filename_code")

        fenced_match = re.search(r"```(\w+)?\n([\s\S]+?)\n```", normalized)
        if fenced_match:
            fenced_lang = (fenced_match.group(1) or "").lower()
            fenced_body = fenced_match.group(2)
            if fenced_lang in {
                "python",
                "py",
                "js",
                "javascript",
                "ts",
                "typescript",
                "java",
                "go",
                "rust",
                "cpp",
                "c",
                "php",
                "ruby",
                "sql",
                "bash",
                "sh",
            }:
                score += 4
                reasons.append("markdown_fenced_code")
            if any(
                token in fenced_body
                for token in ("def ", "class ", "return ", "import ", "function ", "{")
            ):
                score += 2
                reasons.append("fenced_code_body")

        code_markers = (
            "def ",
            "class ",
            "return ",
            "import ",
            "from ",
            "function ",
            "console.log",
            "public ",
            "private ",
            "#include",
            "using namespace",
            "SELECT ",
            "INSERT INTO ",
            "UPDATE ",
            "DELETE FROM ",
            "fn ",
            "let ",
            "const ",
            "var ",
            "if (",
            "for (",
            "while (",
            "=>",
            "std::",
            "print(",
        )
        marker_hits = sum(1 for line in head if any(token in line for token in code_markers))
        if marker_hits >= 2:
            score += 4
            reasons.append("code_markers>=2")
        elif marker_hits == 1:
            score += 2
            reasons.append("code_marker=1")

        indent_lines = sum(1 for line in head if re.match(r"^\s{2,}\S+", line))
        if indent_lines >= 2:
            score += 2
            reasons.append("indented_blocks>=2")

        brace_lines = sum(1 for line in head if "{" in line or "}" in line)
        if brace_lines >= 2:
            score += 1
            reasons.append("braces>=2")

        semicolon_lines = sum(1 for line in head if line.rstrip().endswith(";"))
        if semicolon_lines >= 2:
            score += 1
            reasons.append("semicolons>=2")

        single_line_code_re = re.compile(
            r"(^\s*(def|class|import|from)\s+)|"
            r"(=>)|"
            r"(std::)|"
            r"(console\.log\()|"
            r"(^\s*print\s*\()|"
            r"(^\s*[A-Za-z_][A-Za-z0-9_]*\s*=\s*[^=].+)|"
            r"(SELECT\s+.+\s+FROM\s+)",
            re.IGNORECASE,
        )
        if len(lines) == 1 and single_line_code_re.search(lines[0]):
            score += 3
            reasons.append("single_line_code")

        if len(lines) == 1 and lower_name.endswith(filename_bonus_exts) and re.search(r"^[A-Za-z_][A-Za-z0-9_]*\s*\(.*\)$", lines[0]):
            score += 2
            reasons.append("single_line_call_with_code_filename")

        diff_penalty = self._score_diff(normalized, filename).score
        if diff_penalty >= self._THRESHOLDS["diff"]:
            score -= 4
            reasons.append("diff_penalty")

        log_penalty = self._score_log(normalized, filename).score
        if log_penalty >= self._THRESHOLDS["log"]:
            score -= 3
            reasons.append("log_penalty")

        config_penalty = self._score_config(normalized, filename).score
        if config_penalty >= self._THRESHOLDS["config"] and (
            lower_name.endswith((".env", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf"))
            or normalized.count("=") >= 2
        ):
            score -= 3
            reasons.append("config_penalty")

        prose_lines = sum(
            1
            for line in head
            if re.search(r"[А-Яа-яA-Za-z]{4,}\s+[А-Яа-яA-Za-z]{4,}", line)
            and not any(token in line for token in code_markers)
        )
        if prose_lines >= 2 and marker_hits == 0:
            score -= 2
            reasons.append("prose_penalty")

        return SignalScore(score=score, reasons=reasons)

    def _detect_language_hint(
        self,
        text: str,
        filename: str | None = None,
        mime_type: str | None = None,
    ) -> Optional[str]:
        lower_name = (filename or "").lower()
        for ext, lang in self._EXT_LANGUAGE_MAP.items():
            if lower_name.endswith(ext):
                return lang

        mime = self._normalize_mime_type(mime_type)
        if mime in self._MIME_LANGUAGE_HINTS:
            return self._MIME_LANGUAGE_HINTS[mime]

        lines = (text or "").splitlines()
        head = "\n".join(lines[:40])

        fenced = re.search(r"```(\w+)", text)
        if fenced:
            fenced_lang = fenced.group(1).lower()
            fenced_map = {
                "py": "python",
                "python": "python",
                "js": "javascript",
                "javascript": "javascript",
                "ts": "typescript",
                "typescript": "typescript",
                "sh": "bash",
                "bash": "bash",
            }
            if fenced_lang in fenced_map:
                return fenced_map[fenced_lang]

        if re.search(r"\bdef\s+\w+\(|\bimport\s+\w+|\bfrom\s+\w+\s+import\b", head):
            return "python"
        if re.search(r"\bfunction\b|console\.log|=>", head):
            return "javascript"
        if re.search(r"#include\s*<|std::", head):
            return "cpp"
        if re.search(r"^\s*SELECT\b|\bINSERT INTO\b|\bUPDATE\b|\bDELETE FROM\b", head, re.IGNORECASE):
            return "sql"

        return None

    def _confidence_from_score(self, best_score: int, second_score: Optional[int]) -> float:
        base = min(0.99, 0.58 + best_score * 0.05)
        if second_score is None:
            return round(base, 2)
        gap = best_score - second_score
        if gap >= 3:
            base += 0.08
        elif gap <= 1:
            base -= 0.05
        return round(max(0.5, min(0.99, base)), 2)
