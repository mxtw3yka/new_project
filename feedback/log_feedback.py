import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

BAD_FEEDBACK_REASONS = {
    "wrong_intent": "Не понял задачу",
    "too_shallow": "Слишком поверхностно",
    "hallucination": "Ошибки / галлюцинации",
    "too_long": "Слишком длинно",
    "bad_format": "Неподходящий формат",
    "other": "Другое",
}


class FeedbackLogger:
    def __init__(self, log_dir: str = "logs/feedback"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True, parents=True)
        self.logger = logging.getLogger("feedback")
        self.logger.setLevel(logging.INFO)

        if not self.logger.handlers:
            log_file = self.log_dir / "feedback.jsonl"
            handler = logging.FileHandler(log_file, encoding="utf-8")
            handler.setLevel(logging.INFO)
            formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
            handler.setFormatter(formatter)
            self.logger.addHandler(handler)

    async def log_feedback(
        self,
        user_id: int,
        query: str,
        response: str,
        rating: str,
        feedback_text: str = "",
        metadata: dict[str, Any] | None = None,
        reason_code: str = "",
    ):
        metadata = metadata or {}
        reason_label = BAD_FEEDBACK_REASONS.get(reason_code, "")
        entry = {
            "timestamp": datetime.now().isoformat(),
            "user_id": user_id,
            "query_preview": query[:200] if query else "",
            "response_preview": response[:200] if response else "",
            "rating": rating,
            "feedback_text": feedback_text,
            "reason_code": reason_code,
            "reason_label": reason_label,
            "metadata": metadata,
            "context": {
                "has_code": bool(query),
                "query_length": len(query) if query else 0,
                "response_length": len(response) if response else 0,
            },
        }
        log_file = self.log_dir / "feedback.jsonl"
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self.logger.info(f"Feedback from {user_id}: {rating} - {feedback_text[:50]}")
        except Exception as e:
            error_logger = logging.getLogger("feedback_error")
            error_logger.error(f"Failed to log feddback: {e}")
            raise


feedback_logger = FeedbackLogger()
