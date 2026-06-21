import json
import re

from application.dto.defense_review import DefenseReviewResult, DefenseScoreLabel
from application.dto.defense_session import normalize_defense_category
from generate import generate


class EvaluateDefenseAnswerUseCase:
    async def execute(
        self,
        *,
        code: str,
        language: str | None,
        question_text: str,
        category: str,
        answer_text: str,
        expected_points: list[str] | None = None,
    ) -> DefenseReviewResult:
        expected_points = expected_points or []
        expected_block = "\n".join(
            f"- {item}"
            for item in expected_points
            if str(item).strip()
        ) or "- опорные пункты не заданы"

        prompt = f"""
Ты оцениваешь ответ студента на вопрос по коду.

Верни СТРОГО JSON-объект без markdown и без текста вне JSON.

Формат:
{{
  "total_score": 0,
  "label": "weak|ok|strong",
  "category": "{category}",
  "strengths": ["..."],
  "missing_points": ["..."],
  "improved_answer_hint": "..."
}}

Правила оценки:
- total_score: целое число от 0 до 8
- strong: 6-8, ok: 3-5, weak: 0-2
- оцени ответ относительно КОНКРЕТНОГО кода и КОНКРЕТНОГО вопроса
- не будь излишне строгим
- если ответ по сути верный, не занижай оценку только за краткость
- краткий, но точный ответ может быть нормальным или сильным
- не требуй глубины ради глубины
- не придумывай архитектуру, модули, слои или компоненты там, где их реально нет

Особенно важно:
- если код очень маленький, линейный, тривиальный или состоит из 1-2 простых операций,
  студент может честно сказать, что здесь нет выраженной архитектуры, модулей или декомпозиции
- такой ответ НЕ нужно считать слабым только потому, что он короткий
- ответы вроде:
  "здесь нет выраженной архитектуры, потому что код слишком простой"
  "это одиночный фрагмент без отдельных компонентов"
  "модули выделять не имеет смысла из-за тривиальности решения"
  могут быть хорошими и адекватными
- weak ставь только если ответ реально мимо вопроса, неверный, слишком пустой или вообще не привязан к коду

Как формировать результат:
- strengths: 1-2 коротких пункта, что в ответе уже хорошо
- missing_points: 0-2 коротких пункта, чего не хватило
- improved_answer_hint: одна короткая, мягкая подсказка, как сделать ответ сильнее
- если ответ уже достаточный для масштаба кода, не придирайся
- missing_points и improved_answer_hint должны звучать поддерживающе, а не как жесткая критика
- пиши по-русски
- не пиши сухо и не унижай студента

Код:
```{language or ''}
{code[:100000]}
```

Вопрос:
{question_text}

Категория:
{category}

Что стоило бы затронуть:
{expected_block}

Ответ студента:
{answer_text}
""".strip()

        raw = await generate(prompt, mode="defense_feedback")
        data = self._extract_json(raw)

        total_score = self._clamp_score(data.get("total_score"))
        label = self._normalize_label(
            data.get("label"),
            fallback_score=total_score,
        )
        normalized_category = normalize_defense_category(
            str(data.get("category") or category or "logic")
        )

        result = DefenseReviewResult(
            total_score=total_score,
            label=label,
            category=normalized_category,
            strengths=self._normalize_list(data.get("strengths")) or [
                "По сути ты держишься в рамках вопроса и не уходишь в сторону."
            ],
            missing_points=self._normalize_list(data.get("missing_points")) or [
                "Ответ можно сделать чуть точнее и немного сильнее привязать к коду."
            ],
            improved_answer_hint=str(data.get("improved_answer_hint") or "").strip() or (
                "Добавь одну короткую фразу, почему именно для этого кода такой ответ уместен."
            ),
        )

        return self._soften_trivial_code_review(
            result=result,
            code=code,
            question_text=question_text,
            answer_text=answer_text,
        )

    def _extract_json(self, raw: str) -> dict:
        text = (raw or "").strip()

        fenced = re.search(r"```json\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            text = fenced.group(1).strip()

        if not text.startswith("{"):
            match = re.search(r"(\{.*\})", text, flags=re.DOTALL)
            if match:
                text = match.group(1).strip()

        try:
            return json.loads(text)
        except Exception:
            return {}

    def _clamp_score(self, value) -> int:
        try:
            score = int(value)
        except Exception:
            return 0
        return max(0, min(8, score))

    def _normalize_label(self, value, fallback_score: int = 0) -> DefenseScoreLabel:
        label = str(value or "").strip().lower()
        if label == "weak":
            return "weak"
        if label == "ok":
            return "ok"
        if label == "strong":
            return "strong"
        if fallback_score >= 6:
            return "strong"
        if fallback_score >= 3:
            return "ok"
        return "weak"

    def _normalize_list(self, value) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []

    def _soften_trivial_code_review(
        self,
        *,
        result: DefenseReviewResult,
        code: str,
        question_text: str,
        answer_text: str,
    ) -> DefenseReviewResult:
        if not self._is_trivial_code(code):
            return result

        if not self._question_is_about_structure(question_text):
            return result

        if not self._answer_acknowledges_code_is_simple(answer_text):
            return result

        score = max(result.total_score, 4)
        label = "ok" if score < 6 else result.label

        strengths = list(result.strengths or [])
        missing_points = list(result.missing_points or [])

        if not strengths:
            strengths.append(
                "Ты правильно заметил, что код слишком простой для полноценной структурной декомпозиции."
            )
        elif not any(
            marker in item.lower()
            for item in strengths
            for marker in ("простой", "архит", "декомп", "модул", "компонент", "структур")
        ):
            strengths.insert(
                0,
                "Ты правильно распознал, что для такого простого кода глубокая декомпозиция не требуется.",
            )

        if not missing_points:
            missing_points.append(
                "Можно только чуть яснее объяснить, почему здесь не имеет смысла выделять отдельные компоненты."
            )
        else:
            missing_points = [
                "Можно чуть яснее сформулировать, почему именно для этого кода структурное разделение было бы избыточным."
            ]

        improved_hint = (
            "Добавь одну короткую оговорку: это линейный тривиальный фрагмент, "
            "поэтому отдельных модулей или компонентов здесь естественно нет."
        )

        return DefenseReviewResult(
            total_score=score,
            label=label,
            category=result.category,
            strengths=strengths[:2],
            missing_points=missing_points[:2],
            improved_answer_hint=improved_hint,
        )

    def _is_trivial_code(self, code: str) -> bool:
        text = (code or "").strip()
        if not text:
            return True

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 5:
            return False

        lowered = text.lower()
        complexity_markers = [
            "def ",
            "class ",
            "async ",
            "await ",
            "try:",
            "except",
            "if ",
            "elif ",
            "for ",
            "while ",
            "with ",
            "return ",
        ]
        if any(marker in lowered for marker in complexity_markers):
            return False

        if len(text) > 160:
            return False

        return True

    def _question_is_about_structure(self, question_text: str) -> bool:
        text = (question_text or "").lower()
        keywords = [
            "архитектур",
            "структур",
            "модул",
            "компонент",
            "сло",
            "декомпоз",
            "разделен",
            "responsibility",
            "responsibilit",
        ]
        return any(keyword in text for keyword in keywords)

    def _answer_acknowledges_code_is_simple(self, answer_text: str) -> bool:
        text = (answer_text or "").lower()
        keywords = [
            "код очень простой",
            "слишком простой",
            "тривиаль",
            "нет архитект",
            "нет выраженной архитект",
            "нет модул",
            "нет компонент",
            "нет структур",
            "нечего выделять",
            "нечего декомпоз",
            "один print",
            "один вызов",
            "линейный",
            "без отдельных",
        ]
        return any(keyword in text for keyword in keywords)
