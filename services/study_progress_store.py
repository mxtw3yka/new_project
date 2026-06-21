import hashlib
import json
from datetime import datetime, timedelta, timezone

from application.dto.defense_session import normalize_defense_category
from application.dto.study_progress import StudyProgress


class StudyProgressStore:
    def __init__(self, redis_client):
        self.redis = redis_client

    def _key(self, user_id: int) -> str:
        return f"study_progress:{user_id}"

    def _question_labels_key(self, user_id: int) -> str:
        return f"study_progress:{user_id}:question_labels"

    async def record_session_started(self, user_id: int) -> None:
        key = self._key(user_id)
        await self.redis.hincrby(key, "sessions_started", 1)
        await self.redis.hset(key, "last_activity_at", datetime.now(timezone.utc).isoformat())

    async def record_answer(
        self,
        *,
        user_id: int,
        question_key: str,
        category: str,
        total_score: int,
        label: str,
        weight: float = 1.0,
    ) -> None:
        key = self._key(user_id)
        question_labels_key = self._question_labels_key(user_id)
        now = datetime.now(timezone.utc)
        today = now.date().isoformat()

        try:
            normalized_weight = float(weight)
        except Exception:
            normalized_weight = 1.0

        if normalized_weight < 0:
            normalized_weight = 0.0

        await self._record_training_day(key=key, today=today)

        normalized_category = normalize_defense_category(category)
        normalized_label = self._normalize_label(label, total_score)
        fingerprint = self._fingerprint(question_key or f"{normalized_category}:{total_score}")

        previous_label = await self.redis.hget(question_labels_key, fingerprint)
        is_new_question = previous_label is None
        prev_rank = self._label_rank(previous_label)
        new_rank = self._label_rank(normalized_label)

        categories = self._parse_categories(await self.redis.hget(key, "categories_covered"))
        if normalized_weight > 0 and normalized_category not in categories:
            categories.append(normalized_category)

        category_totals = self._parse_dict(await self.redis.hget(key, "category_totals"))
        category_strong = self._parse_dict(await self.redis.hget(key, "category_strong"))

        if is_new_question:
            await self.redis.hincrby(key, "answers_reviewed", 1)
            await self.redis.hincrbyfloat(key, "progress_points", normalized_weight)

            if normalized_weight > 0:
                category_totals[normalized_category] = int(category_totals.get(normalized_category, 0)) + 1

        if normalized_label == "strong" and prev_rank < self._label_rank("strong"):
            await self.redis.hincrby(key, "strong_answers", 1)
            await self.redis.hincrbyfloat(key, "strong_progress_points", normalized_weight)

            if normalized_weight > 0:
                category_strong[normalized_category] = int(category_strong.get(normalized_category, 0)) + 1

        if new_rank > prev_rank:
            await self.redis.hset(question_labels_key, fingerprint, normalized_label)

        await self.redis.hset(
            key,
            mapping={
                "categories_covered": json.dumps(categories, ensure_ascii=False),
                "category_totals": json.dumps(category_totals, ensure_ascii=False),
                "category_strong": json.dumps(category_strong, ensure_ascii=False),
                "last_activity_at": now.isoformat(),
            },
        )

    async def get_progress(self, user_id: int) -> StudyProgress:
        raw = await self.redis.hgetall(self._key(user_id))
        if not raw:
            return StudyProgress()

        return StudyProgress(
            sessions_started=self._safe_int(raw.get("sessions_started")),
            answers_reviewed=self._safe_int(raw.get("answers_reviewed")),
            strong_answers=self._safe_int(raw.get("strong_answers")),
            progress_points=self._safe_float(raw.get("progress_points")),
            strong_progress_points=self._safe_float(raw.get("strong_progress_points")),
            categories_covered=self._parse_categories(raw.get("categories_covered")),
            category_totals=self._parse_dict(raw.get("category_totals")),
            category_strong=self._parse_dict(raw.get("category_strong")),
            current_streak=self._safe_int(raw.get("current_streak")),
            longest_streak=self._safe_int(raw.get("longest_streak")),
            last_training_date=raw.get("last_training_date"),
            last_activity_at=raw.get("last_activity_at"),
        )

    async def get_stats(self, user_id: int) -> dict:
        progress = await self.get_progress(user_id)
        return {
            "sessions_started": progress.sessions_started,
            "answers_reviewed": progress.answers_reviewed,
            "strong_answers": progress.strong_answers,
            "progress_points": progress.progress_points,
            "strong_progress_points": progress.strong_progress_points,
            "categories_covered": progress.categories_covered,
            "category_totals": progress.category_totals,
            "category_strong": progress.category_strong,
            "current_streak": progress.current_streak,
            "longest_streak": progress.longest_streak,
            "last_training_date": progress.last_training_date,
            "last_activity_at": progress.last_activity_at,
        }

    async def _record_training_day(self, *, key: str, today: str) -> None:
        last_training_date = await self.redis.hget(key, "last_training_date")
        current_streak = self._safe_int(await self.redis.hget(key, "current_streak"))
        longest_streak = self._safe_int(await self.redis.hget(key, "longest_streak"))

        if last_training_date == today:
            return

        if last_training_date:
            try:
                previous_date = datetime.fromisoformat(last_training_date).date()
                today_date = datetime.fromisoformat(today).date()
            except ValueError:
                previous_date = None
                today_date = None

            if previous_date is not None and today_date is not None and previous_date == today_date - timedelta(days=1):
                current_streak += 1
            else:
                current_streak = 1
        else:
            current_streak = 1

        longest_streak = max(longest_streak, current_streak)

        await self.redis.hset(
            key,
            mapping={
                "current_streak": current_streak,
                "longest_streak": longest_streak,
                "last_training_date": today,
            },
        )

    def _fingerprint(self, value: str) -> str:
        normalized = " ".join((value or "").strip().lower().split())
        return hashlib.sha1(normalized.encode("utf-8")).hexdigest()

    def _label_rank(self, value: str | None) -> int:
        return {"weak": 1, "ok": 2, "strong": 3}.get(str(value or "").strip().lower(), 0)

    def _normalize_label(self, value: str | None, total_score: int) -> str:
        normalized = str(value or "").strip().lower()
        if normalized in {"weak", "ok", "strong"}:
            return normalized
        if total_score >= 6:
            return "strong"
        if total_score >= 3:
            return "ok"
        return "weak"

    def _safe_int(self, value) -> int:
        try:
            return int(value or 0)
        except Exception:
            return 0

    def _safe_float(self, value) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    def _parse_categories(self, raw_value) -> list[str]:
        if not raw_value:
            return []
        if isinstance(raw_value, list):
            return [str(item).strip() for item in raw_value if str(item).strip()]
        try:
            parsed = json.loads(raw_value)
        except Exception:
            parsed = [raw_value]
        if not isinstance(parsed, list):
            parsed = [parsed]
        result: list[str] = []
        for item in parsed:
            text = str(item).strip()
            if text and text not in result:
                result.append(text)
        return result

    def _parse_dict(self, raw_value) -> dict[str, int]:
        if not raw_value:
            return {}
        if isinstance(raw_value, dict):
            source = raw_value
        else:
            try:
                source = json.loads(raw_value)
            except Exception:
                source = {}
        if not isinstance(source, dict):
            return {}
        result: dict[str, int] = {}
        for key, value in source.items():
            name = str(key).strip()
            if not name:
                continue
            try:
                result[name] = int(value)
            except Exception:
                result[name] = 0
        return result