from openai import AsyncOpenAI, APITimeoutError
from config import config
import asyncio
import prompts
from services.exeptions import LLMServiceError

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=config.api_key,
    timeout=config.llm_timeout,
)

async def generate(text: str, mode: str = None) -> str:
    mode_key = None
    if mode:
        for key, data in prompts.MODES.items():
            if data.get('title') == mode or key == mode:
                mode_key = key
                break

    system_prompt = prompts.SYSTEM_PROMPTS["default"]
    if mode_key in prompts.SYSTEM_PROMPTS:
        system_prompt = prompts.SYSTEM_PROMPTS[mode_key]

    try:
        completion = await client.chat.completions.create(
            model="arcee-ai/trinity-large-preview:free",
            temperature=0.0,
            messages=[
                {
                    'role': 'system',
                    'content': system_prompt
                },
                {
                    "role": "user",
                    "content": text
                }
            ]
        )
    except (TimeoutError, asyncio.TimeoutError, APITimeoutError) as e:
        raise LLMServiceError(
            'Сервис нейросети долго не отвечает (таймаут). Попробуйте позже или выберите другой режим.'
        ) from e
    except Exception as e:
        err_msg = str(e).lower()
        if 'timeout' in err_msg or 'timed out' in err_msg:
            raise LLMServiceError(
                'Сервис нейросети долго не отвечает. Попробуйте через минуту.'
            ) from e
        raise

    return completion.choices[0].message.content