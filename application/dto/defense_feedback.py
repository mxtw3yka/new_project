from dataclasses import dataclass, field


@dataclass(slots=True)
class DefenseFeedbackItem:
    question_number: int
    question_text: str
    what_is_good: list[str] = field(default_factory=list)
    what_to_improve: list[str] = field(default_factory=list)
    better_answer_example: str = ""


@dataclass(slots=True)
class DefenseBatchFeedbackResult:
    items: list[DefenseFeedbackItem] = field(default_factory=list)
    overall_advice: str = ""