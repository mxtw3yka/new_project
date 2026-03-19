from openai import AsyncOpenAI, APITimeoutError
from config import config
import asyncio
import prompts
from services.exeptions import LLMServiceError
from logger import main_logger

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=config.api_key,
    timeout=config.llm_timeout,
)

PRIMARY_MODEL = "arcee-ai/trinity-large-preview:free"
FALLBACK_MODEL = None


def _resolve_mode_key(mode: str | None) -> str | None:
    if not mode:
        return None

    if mode in prompts.SYSTEM_PROMPTS:
        return mode

    for key, data in prompts.MODES.items():
        if data.get("title") == mode or key == mode:
            return key

    return None


def _extract_content(choice) -> str:
    message = getattr(choice, "message", None)
    if message is None:
        return ""

    content = getattr(message, "content", None)

    if content is None:
        return ""

    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if text:
                    parts.append(text)
            else:
                text = getattr(item, "text", None)
                if text:
                    parts.append(text)
        return "\n".join(parts).strip()

    return str(content).strip()


async def _request_once(text: str, system_prompt: str, model: str) -> str:
    completion = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
    )

    if not completion or not getattr(completion, "choices", None):
        main_logger.error("LLM вернула 0 choices, model=%s", model)
        return ""

    choice = completion.choices[0]
    message = getattr(choice, "message", None)
    content = getattr(message, "content", None)

    main_logger.info(
        "LLM raw response: model=%s, choices=%s, finish_reason=%s, content_is_none=%s, content_len=%s",
        model,
        len(completion.choices),
        getattr(choice, "finish_reason", None),
        content is None,
        len(content) if isinstance(content, str) and content else 0,
    )

    if message is not None:
        try:
            # Очень полезно, когда content=None: видно refusal/tool_calls и прочие поля
            main_logger.info("LLM message dump: %s", message.model_dump(exclude_none=False))
        except Exception:
            pass

    normalized = _extract_content(choice)

    if not normalized:
        main_logger.warning("LLM вернула пустой/None content, model=%s", model)

    return normalized


async def generate(text: str, mode: str = None) -> str:
    mode_key = _resolve_mode_key(mode)

    system_prompt = prompts.SYSTEM_PROMPTS["default"]
    if mode_key in prompts.SYSTEM_PROMPTS:
        system_prompt = prompts.SYSTEM_PROMPTS[mode_key]

    models = [PRIMARY_MODEL]
    if FALLBACK_MODEL:
        models.append(FALLBACK_MODEL)

    try:
        for model_idx, model in enumerate(models):
            for attempt in range(2): 
                response = await _request_once(text, system_prompt, model)

                if response:
                    if attempt > 0 or model_idx > 0:
                        main_logger.info(
                            "LLM ответ получен после повторной попытки: model=%s, attempt=%s",
                            model,
                            attempt + 1,
                        )
                    return response

                main_logger.warning(
                    "Пустой completion от LLM: model=%s, attempt=%s",
                    model,
                    attempt + 1,
                )

                if attempt == 0:
                    await asyncio.sleep(0.7)

            main_logger.warning("Модель %s не дала ответа, пробую следующую", model)

        return ""

    except (TimeoutError, asyncio.TimeoutError, APITimeoutError) as e:
        raise LLMServiceError(
            "Сервис нейросети долго не отвечает (таймаут). Попробуйте позже или выберите другой режим."
        ) from e
    except Exception as e:
        err_msg = str(e).lower()
        if "timeout" in err_msg or "timed out" in err_msg:
            raise LLMServiceError(
                "Сервис нейросети долго не отвечает. Попробуйте через минуту."
            ) from e
        raise