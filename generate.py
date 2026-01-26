from openai import OpenAI

client = OpenAI(
  base_url="https://openrouter.ai/api/v1",
  api_key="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",
)

def generate(text: str) -> str:
    completion = client.chat.completions.create(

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