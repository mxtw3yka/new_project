from dataclasses import dataclass, field
from typing import Literal

DefenseCategory = Literal["logic", "purpose", "risks", "improvements", "structure"]

_CATEGORY_ALIASES: dict[str, DefenseCategory] = {
    "logic": "logic",
    "purpose": "purpose",
    "overview": "purpose",
    "risks": "risks",
    "improvements": "improvements",
    "structure": "structure",
    "architecture": "structure",
}


def normalize_defense_category(value: str | None) -> DefenseCategory:
    normalized = str(value or "").strip().lower()
    return _CATEGORY_ALIASES.get(normalized, "logic")


@dataclass(slots=True)
class DefenseQuestion:
    question_id: str
    text: str
    category: DefenseCategory
    expected_points: list[str] = field(default_factory=list)


@dataclass(slots=True)
class DefenseAnswerAttempt:
    question_id: str
    question_text: str
    category: str
    expected_points: list[str] = field(default_factory=list)
    user_answer: str = ""
    review_label: str = "weak"
    review_score: int = 0
    strengths: list[str] = field(default_factory=list)
    missing_points: list[str] = field(default_factory=list)
    improved_answer_hint: str = ""
    model_answer: str = ""


@dataclass(slots=True)
class DefenseSession:
    session_id: str
    user_id: int
    language: str | None
    detected_kind: str | None
    created_at_iso: str
    questions: list[DefenseQuestion]
    active_question_index: int = 0
    answered_question_ids: list[str] = field(default_factory=list)
    attempts: list[DefenseAnswerAttempt] = field(default_factory=list)
    training_started: bool = False
    complexity_level: str = "normal"
    progress_weight: float = 1.0