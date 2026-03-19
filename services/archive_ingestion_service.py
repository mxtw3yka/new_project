import os
from io import BytesIO
from typing import List, Tuple
from zipfile import BadZipFile
import zipfile
import tarfile
import tempfile
import rarfile

from services.content_detector import ContentDetector

ARCHIVE_EXTENSION = {'.zip', '.rar', '.tar', '.gz', '.tar.gz'}
CODE_EXTENSIONS = {
    '.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt',
    '.json', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.env',
    '.log', '.diff', '.patch',
}
MAX_FILE_SIZE = 10 * 1024 * 1024


class ArchiveIngestionService:
    def __init__(self, code_processor, context_manager):
        self.code_processor = code_processor
        self.context_manager = context_manager
        self.content_detector = ContentDetector()

    async def _extract_from_zip(self, zip_content: BytesIO) -> List[Tuple[str, str]]:
        files = []
        try:
            with zipfile.ZipFile(zip_content) as zf:
                for name in zf.namelist():
                    if not any(name.lower().endswith(ext) for ext in CODE_EXTENSIONS):
                        continue
                    with zf.open(name) as f:
                        content_bytes = f.read(MAX_FILE_SIZE + 1)
                        if len(content_bytes) > MAX_FILE_SIZE:
                            continue
                        content = content_bytes.decode('utf-8', errors='ignore')
                        files.append((name, content))
        except BadZipFile:
            raise
        return files

    async def _extract_from_tar(self, tar_content: BytesIO, filename: str) -> List[Tuple[str, str]]:
        files = []
        mode = 'r:gz' if filename.lower().endswith('.gz') else 'r'
        with tarfile.open(fileobj=tar_content, mode=mode) as tar:
            for member in tar.getmembers():
                if member.isfile() and any(member.name.lower().endswith(ext) for ext in CODE_EXTENSIONS):
                    f = tar.extractfile(member)
                    if f:
                        try:
                            content = f.read().decode('utf-8', errors='ignore')
                            files.append((member.name, content))
                        except Exception:
                            continue
        return files

    async def _extract_from_rar(self, rar_content: BytesIO) -> List[Tuple[str, str]]:
        rar_content.seek(0)
        temp_path = None
        files = []

        try:
            with tempfile.NamedTemporaryFile(suffix='.rar', delete=False) as tmp:
                tmp.write(rar_content.read())
                temp_path = tmp.name

            with rarfile.RarFile(temp_path) as rf:
                for name in rf.namelist():
                    if not any(name.lower().endswith(ext) for ext in CODE_EXTENSIONS):
                        continue
                    try:
                        content = rf.read(name).decode('utf-8')
                    except UnicodeDecodeError:
                        try:
                            content = rf.read(name).decode('cp1251')
                        except Exception:
                            continue
                    except Exception:
                        continue
                    files.append((name, content))
        except Exception:
            return []
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

        return files

    async def process_archive(self, file_name: str, user_id: int, file_bytes: bytes):
        ext = os.path.splitext(file_name)[1].lower()
        if ext not in ARCHIVE_EXTENSION:
            return {
                'ok': False,
                'kind': 'unsupported_archive',
                'message': 'Неподдерживаемый формат архивов'
            }

        files = []
        if ext == '.zip':
            files = await self._extract_from_zip(BytesIO(file_bytes))
        elif ext == '.rar':
            files = await self._extract_from_rar(BytesIO(file_bytes))
        elif ext in ('.tar', '.gz', '.tar.gz'):
            files = await self._extract_from_tar(BytesIO(file_bytes), file_name)

        if not files:
            return {
                'ok': False,
                'kind': 'empty_archive',
                'message': 'Архив пуст'
            }

        summaries = {}
        valid_files = []

        for name, raw_content in files:
            content = raw_content.strip()

            detection = self.content_detector.detect(
                content,
                filename=name,
            )

            if detection.kind == 'empty':
                summaries[name] = {
                    'summary': 'Не удалось проанализировать пустой файл.',
                    'language': None,
                    'code_len': 0,
                    'detected_kind': detection.kind,
                }
                continue

            if len(content) < 20:
                summaries[name] = {
                    'summary': 'Контент слишком короткий для анализа.',
                    'language': None,
                    'code_len': len(content),
                    'detected_kind': detection.kind,
                }
                continue

            if detection.kind == 'plain_text':
                summaries[name] = {
                    'summary': 'Это не похоже на технический контент.',
                    'language': None,
                    'code_len': len(content),
                    'detected_kind': detection.kind,
                }
                continue

            language = (
                detection.language_hint
                or self.context_manager._detect_language(content)
                or 'text'
            )

            summary_result = await self.code_processor.quick_summary(
                code=content,
                language=language
            )

            if summary_result['success']:
                summaries[name] = {
                    'summary': summary_result['message'],
                    'language': language,
                    'code_len': len(content),
                    'detected_kind': detection.kind,
                    'detected_confidence': detection.confidence,
                    'detected_reasons': detection.reasons,
                }
                valid_files.append((name, content, detection, language))
            else:
                summaries[name] = {
                    'summary': f"⚠️ Не удалось проанализировать: {summary_result['message']}",
                    'language': language,
                    'code_len': len(content),
                    'detected_kind': detection.kind,
                    'detected_confidence': detection.confidence,
                    'detected_reasons': detection.reasons,
                }

        if not valid_files:
            return {
                'ok': False,
                'kind': 'no_valid_code_files',
                'message': 'В архиве не найдено подходящих технических файлов'
            }

        first_name, first_content, first_detection, first_language = valid_files[0]

        await self.context_manager.save_context(
            user_id=user_id,
            code=first_content,
            mode=None,
            language=first_language,
            is_from_file=True,
            metadata={
                'source_file': first_name,
                'detected_kind': first_detection.kind,
                'detected_confidence': first_detection.confidence,
                'detected_reasons': first_detection.reasons,
            }
        )

        return {
            'ok': True,
            'kind': 'archive_ok',
            'active_file_name': first_name,
            'active_summary': summaries[first_name]['summary'],
            'summaries': summaries,
            'len_files': len(files),
            'files': [(name, content) for name, content, _, _ in valid_files[:20]],
        }