from dataclasses import dataclass
from typing import Literal

DefenseScoreLabel = Literal["weak", "ok", "strong"]

@dataclass(slots=True)
class DefenseReviewResult:
    total_score: int
    label: DefenseScoreLabel
    category: str
    strengths: list[str]
    missing_points: list[str]
    improved_answer_hint: str