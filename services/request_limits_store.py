from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(slots=True)
class DailyLimitInfo:
    used: int
    limit: int
    remaining: int
    reset_at: datetime


class RequestLimitsStore:
    def __init__(self, redis_client, daily_limit: int = 10):
        self.redis = redis_client
        self.daily_limit = daily_limit

    def _today_key(self, user_id: int, now: datetime) -> str:
        return f"daily_requests:{user_id}:{now.strftime('%Y-%m-%d')}"

    @staticmethod
    def _next_midnight(now: datetime) -> datetime:
        tomorrow = now.date() + timedelta(days=1)
        return datetime.combine(tomorrow, datetime.min.time())

    async def get_info(self, user_id: int) -> DailyLimitInfo:
        now = datetime.now()
        key = self._today_key(user_id, now)
        raw = await self.redis.get(key)
        used = int(raw) if raw else 0
        limit = self.daily_limit
        remaining = max(limit - used, 0)
        reset_at = self._next_midnight(now)

        return DailyLimitInfo(
            used=used,
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
        )

    async def can_consume(self, user_id: int) -> bool:
        info = await self.get_info(user_id)
        return info.remaining > 0

    async def consume(self, user_id: int) -> DailyLimitInfo:
        now = datetime.now()
        key = self._today_key(user_id, now)
        reset_at = self._next_midnight(now)

        used = await self.redis.incr(key)

        ttl_seconds = max(int((reset_at - now).total_seconds()), 1)
        await self.redis.expire(key, ttl_seconds)

        limit = self.daily_limit
        remaining = max(limit - int(used), 0)

        return DailyLimitInfo(
            used=int(used),
            limit=limit,
            remaining=remaining,
            reset_at=reset_at,
        )