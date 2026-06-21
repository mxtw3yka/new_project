import os
import platform
import shutil
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Literal
from zipfile import BadZipFile

import rarfile

from services.archive_policy import (
    MAX_FILE_SIZE,
    get_archive_extension,
    is_supported_archive_member,
)
from services.file_content_service import FileContentService


@dataclass(slots=True)
class ExtractedArchiveFile:
    name: str
    content: str


class ArchiveExtractorService:
    def __init__(
        self,
        file_content_service: FileContentService | None = None,
        max_file_size: int = MAX_FILE_SIZE,
    ):
        self.file_content_service = file_content_service or FileContentService()
        self.max_file_size = max_file_size

    async def extract(self, file_name: str, file_bytes: bytes) -> list[ExtractedArchiveFile]:
        ext = get_archive_extension(file_name)

        if ext == ".zip":
            return await self._extract_from_zip(BytesIO(file_bytes))

        if ext == ".rar":
            return await self._extract_from_rar(BytesIO(file_bytes))

        if ext in {".tar", ".gz", ".tar.gz"}:
            return await self._extract_from_tar(BytesIO(file_bytes), file_name)

        return []

    async def _extract_from_zip(self, zip_content: BytesIO) -> list[ExtractedArchiveFile]:
        files: list[ExtractedArchiveFile] = []

        try:
            with zipfile.ZipFile(zip_content) as zf:
                for name in zf.namelist():
                    if not is_supported_archive_member(name):
                        continue

                    with zf.open(name) as f:
                        content_bytes = f.read(self.max_file_size + 1)
                        if len(content_bytes) > self.max_file_size:
                            continue

                        content = self.file_content_service.decode_bytes(
                            content_bytes,
                            allow_lossy_utf8=True,
                        )
                        if content is None:
                            continue

                        files.append(
                            ExtractedArchiveFile(
                                name=name,
                                content=self.file_content_service.normalize_text(content),
                            )
                        )
        except BadZipFile:
            raise

        return files

    async def _extract_from_tar(
        self,
        tar_content: BytesIO,
        filename: str,
    ) -> list[ExtractedArchiveFile]:
        files: list[ExtractedArchiveFile] = []

        tar_content.seek(0)
        mode: Literal["r:", "r:gz"] = "r:gz" if filename.lower().endswith(".gz") else "r:"

        with tarfile.open(fileobj=tar_content, mode=mode) as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue

                if not is_supported_archive_member(member.name):
                    continue

                if member.size and member.size > self.max_file_size:
                    continue

                extracted = tar.extractfile(member)
                if not extracted:
                    continue

                try:
                    content_bytes = extracted.read(self.max_file_size + 1)
                    if len(content_bytes) > self.max_file_size:
                        continue

                    content = self.file_content_service.decode_bytes(
                        content_bytes,
                        allow_lossy_utf8=True,
                    )
                    if content is None:
                        continue

                    files.append(
                        ExtractedArchiveFile(
                            name=member.name,
                            content=self.file_content_service.normalize_text(content),
                        )
                    )
                except Exception:
                    continue

        return files

    async def _extract_from_rar(self, rar_content: BytesIO) -> list[ExtractedArchiveFile]:
        rar_content.seek(0)
        temp_path: str | None = None
        files: list[ExtractedArchiveFile] = []

        if not self._configure_rar_backend():
            return []

        try:
            with tempfile.NamedTemporaryFile(suffix=".rar", delete=False) as tmp:
                tmp.write(rar_content.read())
                temp_path = tmp.name

            with rarfile.RarFile(temp_path) as rf:
                for info in rf.infolist():
                    if info.is_dir():
                        continue

                    if not is_supported_archive_member(info.filename):
                        continue

                    if info.file_size and info.file_size > self.max_file_size:
                        continue

                    try:
                        with rf.open(info) as extracted:
                            content_bytes = extracted.read(self.max_file_size + 1)

                        if len(content_bytes) > self.max_file_size:
                            continue

                        content = self.file_content_service.decode_bytes(
                            content_bytes,
                            allow_lossy_utf8=True,
                        )
                        if content is None:
                            continue

                        files.append(
                            ExtractedArchiveFile(
                                name=info.filename,
                                content=self.file_content_service.normalize_text(content),
                            )
                        )
                    except Exception:
                        continue
        except Exception:
            return []
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

        return files

    def _configure_rar_backend(self) -> bool:
        explicit_tool = os.getenv("UNRAR_TOOL_PATH")
        if explicit_tool:
            return self._try_activate_unrar_tool(explicit_tool)

        if platform.system().lower() == "windows":
            bundled_unrar = self._get_bundled_windows_unrar_path()
            if bundled_unrar and self._try_activate_unrar_tool(str(bundled_unrar)):
                return True

        for tool_name in ("unrar", "unar", "7z", "7zz", "bsdtar"):
            tool_path = shutil.which(tool_name)
            if not tool_path:
                continue

            if self._try_activate_tool(tool_name, tool_path):
                return True

        return False

    def _try_activate_unrar_tool(self, tool_path: str) -> bool:
        try:
            rarfile.UNRAR_TOOL = tool_path
            rarfile.tool_setup(force=True)
            return True
        except Exception:
            return False

    def _try_activate_tool(self, tool_name: str, tool_path: str) -> bool:
        try:
            if tool_name == "unrar":
                rarfile.UNRAR_TOOL = tool_path
            elif tool_name == "unar":
                rarfile.UNAR_TOOL = tool_path
            elif tool_name in {"7z", "7zz"}:
                rarfile.SEVENZIP_TOOL = tool_path
            elif tool_name == "bsdtar":
                rarfile.BSDTAR_TOOL = tool_path
            else:
                return False

            rarfile.tool_setup(force=True)
            return True
        except Exception:
            return False

    def _get_bundled_windows_unrar_path(self) -> Path | None:
        project_root = Path(__file__).resolve().parent.parent
        bundled_path = project_root / "UnRAR.exe"
        return bundled_path if bundled_path.exists() else None