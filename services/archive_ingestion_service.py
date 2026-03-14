import os
from io import BytesIO
from typing import List, Tuple
from zipfile import BadZipFile
import zipfile
import tarfile
import tempfile
import rarfile

ARCHIVE_EXTENSION = {'.zip', '.rar', '.tar', '.gz', '.tar.gz'}
CODE_EXTENSIONS = {'.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt'}
MAX_FILE_SIZE = 10 * 1024 * 1024

class ArchiveIngestionService:
    def __init__(self, code_processor, context_manager):
        self.code_processor = code_processor
        self.context_manager = context_manager

    async def _extract_from_zip(self, zip_content: BytesIO) -> List[Tuple[str, str]]:
        codes = []
        try:
            with zipfile.ZipFile(zip_content) as zf:
                for name in zf.namelist():
                    if not any(name.endswith(ext) for ext in CODE_EXTENSIONS):
                        continue
                    with zf.open(name) as f:
                        content_bytes = f.read(MAX_FILE_SIZE + 1)
                        if len(content_bytes) > MAX_FILE_SIZE:
                            continue
                        content = content_bytes.decode('utf-8', errors='ignore')
                        codes.append((name, content))
        except BadZipFile:
            raise
        return codes

    async def _extract_from_tar(self, tar_content: BytesIO, filename: str) -> List[Tuple[str, str]]:
        codes = []
        mode = 'r:gz' if filename.lower().endswith('.gz') else 'r'
        with tarfile.open(fileobj=tar_content, mode=mode) as tar:
            for member in tar.getmembers():
                if member.isfile() and os.path.splitext(member.name)[1].lower() in CODE_EXTENSIONS:
                    f = tar.extractfile(member)
                    if f:
                        try:
                            content = f.read().decode('utf-8')
                            codes.append((member.name, content))
                        except:
                            continue
        return codes

    async def _extract_from_rar(self, rar_content: BytesIO) -> List[Tuple[str, str]]:
        rar_content.seek(0)
        temp_path = None
        codes = []
        try:
            with tempfile.NamedTemporaryFile(suffix='.rar', delete=False) as tmp:
                tmp.write(rar_content.read())
                temp_path = tmp.name
            with rarfile.RarFile(temp_path) as rf:
                for name in rf.namelist():
                    if os.path.splitext(name)[1].lower() in CODE_EXTENSIONS:
                        try:
                            content = rf.read(name).decode('utf-8')
                            codes.append((name, content))
                        except UnicodeDecodeError:
                            try:
                                content = rf.read(name).decode('cp1251')
                                codes.append((name, content))
                            except Exception as e:
                                continue
                        except Exception as e:
                            continue
        except Exception as e:
            return []
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)
        return codes

                    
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
        for idx, (name, code) in enumerate(files):
            clear_code = code.strip()
            if not clear_code:
                summaries[name] = {
                    'summary': 'Не удалось проанализировать пустой файл.',
                    'language': None,
                    'code_len': len(clear_code)
                }
                continue
            if len(clear_code) < 20:
                summaries[name] = {
                    'summary': 'Код очень короткий',
                    'language': None,
                    'code_len': len(clear_code)
                }
                continue
            if not self.code_processor.looks_like_code(clear_code):
                summaries[name] = {
                    'summary': 'Это не похоже на программный код',
                    'language': None,
                    'code_len': len(clear_code)
                }
                continue
            language = self.context_manager._detect_language(clear_code)
            summary_result = await self.code_processor.quick_summary(code=clear_code, language=language)
            if summary_result['success']:
                summaries[name] = {
                'summary': summary_result['message'],
                'language': language,
                'code_len': len(clear_code)
            }
                valid_files.append((name, clear_code))
            else:
                summaries[name] = {
            "summary": f"⚠️ Не удалось проанализировать: {summary_result['message']}",
            "language": language,
            "code_len": len(clear_code),
            }
        if not valid_files:
            return {
                'ok': False,
                'kind': 'no_valid_code_files',
                'message': 'В архиве не найдено подходящих файлов с кодом'
            }
        first_name, first_code = valid_files[0]
        await self.context_manager.save_context(
            user_id=user_id,
            code=first_code,
            mode=None,
            language=summaries[first_name]['language'],
            is_from_file=True,
            metadata={'source_file': first_name}
            )
        return {
            "ok": True,
            "kind": "archive_ok",
            "active_file_name": first_name,
            "active_summary": summaries[first_name]["summary"],
            "summaries": summaries,
            'len_files': len(files),
            'files': valid_files[:20]}

        