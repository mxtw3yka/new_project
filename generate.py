from openai import AsyncOpenAI
from config import config
import asyncio

client = AsyncOpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key=config.api_key,
)

async def generate(text: str) -> str:
    completion = await client.chat.completions.create(

    model="deepseek/deepseek-chat",
    messages=[
        {
            'role' : 'system',
            'content': 'Ты полезный AI-ассистент для ревью кода. Отвечай на русском языке'
        },
        
        
        {
        "role": "user",
        "content": text + 'Сделай код ревью'
        }
    ]
    )
    response = completion.choices[0].message.content
    print(f'Запрос: {text}')
    print(f'Ответ: {response}')

    return response