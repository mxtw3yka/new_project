from openai import AsyncOpenAI
from config import config
import asyncio

client = AsyncOpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key=config.api_key,
)

async def generate(text: str) -> str:
    completion = await client.chat.completions.create(

    model="openai/gpt-4o-mini",
    temperature=0.1,
    max_tokens=4096,
    messages=[
        {
            'role' : 'system',
            'content': '''Ты опытный senior разработчик. Отвечай на русском языке.
Форматируй ответ в Markdown для Telegram: используй *жирный* для заголовков, `код` для имён переменных/функций, блоки ```python или ``` для примеров кода (с указанием языка для подсветки синтаксиса). Закрывай все теги: каждая * должна иметь пару, каждый ` — пару.'''
        },
        
        
        {
        "role": "user",
        "content": text
        }
    ]
    )
    response = completion.choices[0].message.content
    print(f'Запрос: {text}')
    print(f'Ответ: {response}')

    return response