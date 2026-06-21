import json
from dataclasses import asdict

from application.dto.defense_session import (
    DefenseAnswerAttempt,
    DefenseQuestion,
    DefenseSession,
)


class DefenseSessionStore:
    def __init__(self, redis_client, ttl_seconds: int = 3 * 24 * 3600):
        self.redis = redis_client
        self.ttl_seconds = ttl_seconds

    def _key(self, user_id: int) -> str:
        return f"defense_session:{user_id}"

    async def save(self, session: DefenseSession) -> None:
        payload = asdict(session)
        key = self._key(session.user_id)
        await self.redis.set(
            key,
            json.dumps(payload, ensure_ascii=False),
            ex=self.ttl_seconds,
        )

    async def get(self, user_id: int) -> DefenseSession | None:
        raw = await self.redis.get(self._key(user_id))
        if not raw:
            return None

        obj = json.loads(raw)
        questions = [DefenseQuestion(**q) for q in obj.get("questions", [])]
        attempts = [DefenseAnswerAttempt(**a) for a in obj.get("attempts", [])]

        obj["questions"] = questions
        obj["attempts"] = attempts
        return DefenseSession(**obj)

    async def delete(self, user_id: int) -> None:
        await self.redis.delete(self._key(user_id))
