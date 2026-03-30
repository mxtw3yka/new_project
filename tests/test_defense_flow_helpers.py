from application.dto.defense_session import DefenseQuestion, DefenseSession
from routers.defense_flow import _current_question, _progress_text


def make_session(active_index: int = 0, answered: list[str] | None = None) -> DefenseSession:
    return DefenseSession(
        session_id="s1",
        user_id=1,
        language="python",
        detected_kind="code",
        created_at_iso="2026-03-29T00:00:00+00:00",
        questions=[
            DefenseQuestion(question_id="1", text="Q1", category="purpose"),
            DefenseQuestion(question_id="2", text="Q2", category="structure"),
            DefenseQuestion(question_id="3", text="Q3", category="logic"),
        ],
        active_question_index=active_index,
        answered_question_ids=answered or [],
        training_started=True,
    )


def test_current_question_returns_question_by_active_index():
    session = make_session(active_index=1)
    question = _current_question(session)

    assert question is not None
    assert question.question_id == "2"
    assert question.text == "Q2"


def test_current_question_clamps_too_large_index():
    session = make_session(active_index=99)
    question = _current_question(session)

    assert question is not None
    assert question.question_id == "3"


def test_progress_text_uses_answered_count():
    session = make_session(answered=["1", "3"])
    assert _progress_text(session) == "Отвечено: 2/3"