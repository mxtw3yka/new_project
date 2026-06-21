from pathlib import Path

MAX_FILE_SIZE = 10 * 1024 * 1024

MAX_ARCHIVE_FILE_COUNT = 25
MAX_ACCEPTED_ARCHIVE_FILE_COUNT = 12
MAX_ARCHIVE_TOTAL_TEXT_CHARS = 60_000
MIN_ARCHIVE_TEXT_CHARS = 20
MAX_ARCHIVE_TEXT_CHARS = 12_000
MAX_AUTO_SUMMARY_FILES = 1

SKIP_ARCHIVE_FILENAMES = {
    ".ds_store",
    "thumbs.db",
}

SKIP_ARCHIVE_DIR_NAMES = {
    "__macosx",
    ".git",
    "__pycache__",
    "node_modules",
    "venv",
    ".venv",
    ".pytest_cache",
    "dist",
    "build",
    ".idea",
}

SUPPORTED_TEXT_EXTENSIONS = {
    "py",
    "js",
    "ts",
    "tsx",
    "jsx",
    "java",
    "kt",
    "kts",
    "go",
    "rs",
    "cpp",
    "c",
    "h",
    "hpp",
    "cs",
    "php",
    "rb",
    "swift",
    "scala",
    "sql",
    "sh",
    "bash",
    "zsh",
    "ps1",
    "yaml",
    "yml",
    "json",
    "json5",
    "toml",
    "ini",
    "cfg",
    "conf",
    "env",
    "xml",
    "html",
    "css",
    "scss",
    "md",
    "txt",
    "log",
    "diff",
    "patch",
    "dockerfile",
}

SUPPORTED_TEXT_SPECIAL_FILENAMES = {
    "dockerfile",
    ".env",
    "makefile",
    "procfile",
}

SUPPORTED_ARCHIVE_EXTENSIONS = {
    ".zip",
    ".rar",
    ".tar",
    ".gz",
    ".tar.gz",
}

SUPPORTED_ARCHIVE_MEMBER_EXTENSIONS = {
    f".{ext}" for ext in SUPPORTED_TEXT_EXTENSIONS if ext not in {"dockerfile"}
} | {".env"}


def get_archive_extension(filename: str) -> str:
    lowered = (filename or "").strip().lower()
    if lowered.endswith(".tar.gz"):
        return ".tar.gz"
    return Path(lowered).suffix


def is_supported_archive(filename: str) -> bool:
    return get_archive_extension(filename) in SUPPORTED_ARCHIVE_EXTENSIONS


def is_supported_single_file(filename: str) -> bool:
    lowered = (filename or "").strip().lower()
    if not lowered:
        return False

    ext = Path(lowered).suffix.lstrip(".")
    if ext:
        return ext in SUPPORTED_TEXT_EXTENSIONS

    return Path(lowered).name in SUPPORTED_TEXT_SPECIAL_FILENAMES


def is_supported_archive_member(member_name: str) -> bool:
    lowered = (member_name or "").strip().lower()
    if not lowered:
        return False

    base_name = Path(lowered).name
    if base_name in SUPPORTED_TEXT_SPECIAL_FILENAMES:
        return True

    return any(lowered.endswith(ext) for ext in SUPPORTED_ARCHIVE_MEMBER_EXTENSIONS)