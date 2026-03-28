import json
from dataclasses import asdict
from datetime import datetime

from application.dto.profile_history import HistoryEntry


class ProfileHistoryStore:
    def __init__(self, redis_client, limit: int = 20):
        self.redis = redis_client
        self.limit = limit

    def _key(self, user_id: int):
        return f'profile_history:{user_id}'
    
    async def append(self, user_id: int, entry: HistoryEntry) -> None:
        payload = asdict(entry)
        payload['created_at'] = entry.created_at.isoformat()
        key = self._key(user_id)
        await self.redis.lpush(key, json.dumps(payload, ensure_ascii=False))
        await self.redis.ltrim(key, 0, self.limit - 1)
    
    async def list_entries(self, user_id: int, limit: int = 10) -> list[HistoryEntry]:
        key = self._key(user_id)
        raw_items = await self.redis.lrange(key, 0, limit - 1)
        result = []
        for raw in raw_items:
            obj = json.loads(raw)
            obj['created_at'] = datetime.fromisoformat(obj['created_at'])
            result.append(HistoryEntry(**obj))
        return result
    
    async def get_entry(self, user_id: int, entry_id: str) -> HistoryEntry | None:
        items = await self.list_entries(user_id, limit=self.limit)
        for item in items:
            if item.entry_id == entry_id:
                return item
        return None