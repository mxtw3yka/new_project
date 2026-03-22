import os
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from io import BytesIO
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
        mode = "r:gz" if filename.lower().endswith(".gz") else "r"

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
        temp_path = None
        files: list[ExtractedArchiveFile] = []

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
                        content_bytes = rf.read(info.filename)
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