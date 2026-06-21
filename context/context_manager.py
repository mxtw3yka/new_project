import json
from dataclasses import dataclass
from datetime import datetime, timedelta

import redis.asyncio as aioredis

from logger import main_logger


@dataclass
class UserContext:
    code: str
    language: str
    timestamp: datetime
    metadata: dict
    is_from_file: bool = False
    mode: str | None = None


class ContextManager:
    def __init__(self, redis_client: aioredis.Redis):
        self.redis = redis_client
        self.expiry_time = timedelta(minutes=30)

    async def save_context(
        self,
        user_id: int,
        code: str,
        mode: str | None = None,
        language: str | None = None,
        is_from_file: bool = False,
        metadata: dict | None = None,
    ):
        key = f"context:{user_id}"
        context_data = {
            "code": code,
            "language": language or self._detect_language(code),
            "mode": mode,
            "timestamp": datetime.now().isoformat(),
            "metadata": metadata or {},
            "is_from_file": is_from_file,
        }
        await self.redis.setex(key, int(self.expiry_time.total_seconds()), json.dumps(context_data))

    async def get_context(self, user_id: int) -> UserContext | None:
        key = f"context:{user_id}"
        data = await self.redis.get(key)
        if not data:
            main_logger.warning(f"[GET CONTEXT] MISS — key={key} не найден в Redis")
            return None
        try:
            obj = json.loads(data)
            obj["timestamp"] = datetime.fromisoformat(obj["timestamp"])
            ctx = UserContext(**obj)
            main_logger.info(
                f"[GET CONTEXT] HIT — user={user_id} | code_len={len(ctx.code)} | mode={ctx.mode!r} | TTL оставшийся ~{await self.redis.ttl(key)} сек"
            )
            return ctx
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            main_logger.error(f"Критическая ошибка загрузки контекста {key}: {e}", exc_info=True)
            return None
        except Exception as f:
            main_logger.error(f"Критическая ошибка сохранения контекста: {f}")
            return None

    async def clear_context(self, user_id: int):
        key = f"context:{user_id}"
        await self.redis.delete(key)

    def _detect_language(self, code: str) -> str:
        code_lower = code.lower()
        if "#include" in code_lower or "int main" in code_lower or "std::" in code_lower:
            return "C++"
        if "<?php" in code_lower or "<?" in code_lower:
            return "PHP"

        if "def " in code_lower or "import " in code_lower or "print(" in code_lower:
            return "Python"

        if "function " in code_lower or "const " in code_lower or "let " in code_lower:
            return "JavaScript"

        if "public class" in code_lower or "void " in code_lower:
            return "Java"

        return "text"
