from openai import AsyncOpenAI
from config import config
import asyncio
import prompts

client = AsyncOpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key=config.api_key,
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
    
    completion = await client.chat.completions.create(
        model="arcee-ai/trinity-large-preview:free",
        temperature=0.1,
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
    
    return completion.choices[0].message.content