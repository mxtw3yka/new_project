from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Optional
import asyncio

@dataclass
class UserContext:
    code: str
    language: str
    mode: str
    timestamp: datetime
    metadata: Dict
    is_from_file: bool = False

class ContextManager:
    def __init__(self):
        self.user_contexts: Dict[int, UserContext] = {}
        self.expiry_time = timedelta(minutes=30)
        self.lock = asyncio.Lock()
    async def save_context(self, user_id: int, code: str, mode: str, language: Optional[str] = None, is_from_file: bool = False):
        async with self.lock:
            self.user_contexts[user_id] = UserContext(
                code=code,
                language=language or self._detect_language(code),
                mode=mode,
                timestamp=datetime.now(),
                metadata={},
                is_from_file=is_from_file
            )        
    async def get_context(self, user_id: int) -> Optional[UserContext]:
        async with self.lock:
            context = self.user_contexts.get(user_id)
            if context and datetime.now() - context.timestamp < self.expiry_time:
                return context
            return None
    async def clear_context(self, user_id: int):
        self.user_contexts.pop(user_id, None)
    
    def _detect_language(self, code: str) -> str:
        code_lower = code.lower()
        if 'def ' in code_lower or 'import ' in code_lower or 'print(' in code_lower:
            return 'python'
        elif 'function ' in code_lower or 'const ' in code_lower or 'let ' in code_lower:
            return 'javascript'
        elif 'public class' in code_lower or 'void ' in code_lower:
            return 'java'
        elif '<?php' in code_lower or '$' in code_lower:
            return 'php'
        elif '#include' in code_lower or 'int main' in code_lower:
            return 'c/c++'
        else:
            return 'text'

