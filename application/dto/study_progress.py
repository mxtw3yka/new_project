from dataclasses import dataclass, field


@dataclass(slots=True)
class StudyProgress:
    sessions_started: int = 0
    answers_reviewed: int = 0
    strong_answers: int = 0

    progress_points: float = 0.0
    strong_progress_points: float = 0.0

    categories_covered: list[str] = field(default_factory=list)
    category_totals: dict[str, int] = field(default_factory=dict)
    category_strong: dict[str, int] = field(default_factory=dict)

    current_streak: int = 0
    longest_streak: int = 0
    last_training_date: str | None = None
    last_activity_at: str | None = None
