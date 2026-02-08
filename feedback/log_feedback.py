import json
from datetime import datetime
from pathlib import Path
from typing import Dict, Any
import logging

class FeedbackLogger:
    def __init__(self, log_dir: str = 'logs/feedback'):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(exist_ok=True, parents=True)
        self.logger = logging.getLogger('feedback')

        handler = logging.FileHandler(self.log_dir / 'feedback.jsonl')
        handler.setLevel(logging.INFO)
        self.logger.addHandler(handler)

    async def log_feedback(self, user_id: int, query: str, response: str, rating: str, feedback_text: str = '', metadata: Dict[str, Any] = None):
        entry = {
            "timestamp": datetime.now().isoformat(),
            "user_id": user_id,
            "query_preview": query[:200] if query else "",
            "response_preview": response[:200] if response else "",
            "rating": rating,
            "feedback_text": feedback_text,
            "metadata": metadata or {},
            "context": {
                "has_code": bool(query),
                "query_length": len(query) if query else 0
            }
        }
        with open(self.log_dir / 'feedback.json1', 'a', encoding='utf-8') as f:
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')

        self.logger.info(f'Feedback from {user_id}: {rating} - {feedback_text[:50]}')

feedback_logger = FeedbackLogger()


