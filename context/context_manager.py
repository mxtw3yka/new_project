from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Optional
import json
import redis.asyncio as aioredis

@dataclass
class UserContext:
    code: str
    language: str
    mode: str
    timestamp: datetime
    metadata: Dict
    is_from_file: bool = False

class ContextManager:
    def __init__(self,redis_client: aioredis.Redis):
        self.redis = redis_client
        self.expiry_time = timedelta(minutes=30)
    async def save_context(self, user_id: int, code: str, mode: str, language: Optional[str] = None, is_from_file: bool = False):
        key = f'context:{user_id}'
        context_data = {
            'code': code,
            'language': language or self._detect_language(code),
            'mode': mode,
            'timestamp': datetime.now().isoformat(),
            'metadata': {},
            'is_from_file': is_from_file
        }
        await self.redis.setex(key, int(self.expiry_time.total_seconds()), json.dumps(context_data))
    async def get_context(self, user_id: int) -> Optional[UserContext]:
        key = f'context:{user_id}'
        data = await self.redis.get(key)
        if not data:
            return None
        try:
            obj = json.loads(data)
            obj['timestamp'] = datetime.fromisoformat(obj['timestamp'])
            return UserContext(**obj)
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            return None
    async def clear_context(self, user_id: int):
        key = f'context:{user_id}'
        await self.redis.delete(key)
    def _detect_language(self, code: str) -> str:
        code_lower = code.lower()
        if '#include' in code_lower or 'int main' in code_lower or 'std::' in code_lower:
            return 'c/c++'
        elif '<?php' in code_lower or '$' in code_lower:
            return 'php'
        elif 'def ' in code_lower or 'import ' in code_lower or 'print(' in code_lower:
            if "#include" not in code_lower:
                return 'python'
        elif 'function ' in code_lower or 'const ' in code_lower or 'let ' in code_lower:
            return 'javascript'
        elif 'public class' in code_lower or 'void ' in code_lower:
            if 'cout' not in code_lower and 'cin' not in code_lower and 'using namespace' not in code_lower:
                return 'java'
        if 'cout' in code_lower or 'cin' in code_lower or 'using namespace' in code_lower:
            return 'c/c++'
        else:
            return 'text'
