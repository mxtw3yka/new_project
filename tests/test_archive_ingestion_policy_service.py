import pytest

from application.dto.archive_member_policy import ArchiveMemberPolicyCommand
from services.archive_ingestion_policy_service import ArchiveIngestionPolicyService


class FakeFileContentService:
    def __init__(self, *, binary_like: bool = False):
        self.binary_like = binary_like

    def normalize_text(self, text: str | None) -> str:
        return (text or "").replace("\ufeff", "").strip()

    def looks_like_unsupported_text_content(self, text: str) -> bool:
        return self.binary_like


@pytest.fixture
def service():
    return ArchiveIngestionPolicyService()


@pytest.mark.parametrize(
    ("raw_name", "expected"),
    [
        (None, ""),
        ("", ""),
        ("   ", ""),
        ("main.py", "main.py"),
        ("./main.py", "main.py"),
        ("./src/main.py", "src/main.py"),
        (r".\src\main.py", "src/main.py"),
        ("  ./src/utils/helper.py  ", "src/utils/helper.py"),
        ("////src/main.py////", "src/main.py"),
    ],
)
def test_normalize_member_name(service, raw_name, expected):
    assert service.normalize_member_name(raw_name) == expected


@pytest.mark.parametrize(
    "path",
    [
        "__MACOSX/file.py",
        "__MACOSX/src/main.py",
        ".git/config",
        "project/.git/config",
        "__pycache__/main.cpython-313.pyc",
        "src/__pycache__/main.cpython-313.pyc",
        "node_modules/react/index.js",
        "frontend/node_modules/react/index.js",
        "venv/lib/site-packages/pkg.py",
        ".venv/lib/site-packages/pkg.py",
        ".pytest_cache/v/cache/nodeids",
        "dist/app.js",
        "build/output.txt",
        ".idea/workspace.xml",
        ".DS_Store",
        "Thumbs.db",
        "src/.DS_Store",
        "assets/Thumbs.db",
    ],
)
def test_should_skip_path_returns_true_for_garbage_paths(service, path):
    assert service.should_skip_path(path) is True


@pytest.mark.parametrize(
    "path",
    [
        "main.py",
        "src/main.py",
        "./src/main.py",
        r".\src\main.py",
        "config/settings.json",
        "docs/readme.md",
        "logs/app.log",
        ".env",
        "docker/Dockerfile",
    ],
)
def test_should_skip_path_returns_false_for_valid_paths(service, path):
    assert service.should_skip_path(path) is False


def test_should_skip_path_returns_true_for_empty_path(service):
    assert service.should_skip_path("") is True


@pytest.mark.parametrize(
    ("name", "content", "expected_reason"),
    [
        ("__MACOSX/main.py", "print('hello')", "garbage_path"),
        (".git/config", "[core]", "garbage_path"),
        ("src/.DS_Store", "abc", "garbage_path"),
    ],
)
def test_evaluate_member_skips_garbage_paths(name, content, expected_reason):
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService()
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(name=name, content=content)
    )

    assert result.action == "skip"
    assert result.reason == expected_reason
    assert result.content_len == len(result.normalized_content)


def test_evaluate_member_skips_empty_content():
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService()
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(name="src/main.py", content="   \n\t  ")
    )

    assert result.action == "skip"
    assert result.reason == "empty_content"
    assert result.normalized_name == "src/main.py"
    assert result.normalized_content == ""
    assert result.content_len == 0


def test_evaluate_member_skips_short_content():
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService(),
        min_text_chars=20,
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(name="src/main.py", content="print('hi')")
    )

    assert result.action == "skip"
    assert result.reason == "short_content"


def test_evaluate_member_skips_too_large_content():
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService(),
        max_text_chars=10,
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(
            name="src/main.py",
            content="print('hello world')",
        )
    )

    assert result.action == "skip"
    assert result.reason == "too_large"


def test_evaluate_member_skips_binary_like_content():
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService(binary_like=True),
        min_text_chars=1,
        max_text_chars=1000,
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(
            name="src/main.py",
            content="print('hello')",
        )
    )

    assert result.action == "skip"
    assert result.reason == "binary_like"


def test_evaluate_member_accepts_valid_file():
    service = ArchiveIngestionPolicyService(
        file_content_service=FakeFileContentService(),
        min_text_chars=5,
        max_text_chars=1000,
    )

    result = service.evaluate_member(
        ArchiveMemberPolicyCommand(
            name=r".\src\main.py",
            content="  print('hello')  \n",
        )
    )

    assert result.action == "accept"
    assert result.reason == "ok"
    assert result.normalized_name == "src/main.py"
    assert result.normalized_content == "print('hello')"