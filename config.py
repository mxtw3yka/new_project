import os
from dataclasses import dataclass
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()

@dataclass
class BotConfig:
    token: str
    admin_ids: List[int]
    logging_level: str
    max_message_len: int
    api_key: str
    min_message_len: int
    redis_host: str
    redis_port: int
    redis_db: int
    redis_password: Optional[str]
    cache_ttl: int
    cache_prefix: str
    llm_timeout: int
    proxy_url: str

    @classmethod
    def from_env(cls):
        token = os.getenv('BOT_TOKEN')
        if not token:
            raise ValueError('BOT_TOKEN не найден в переменных окружения')
        api_key = os.getenv('API_TOKEN')
        if not api_key:
            raise ValueError('API_TOKEN не найден в переменных окружения')
        admin_ids_str = os.getenv('ADMIN_IDS','')
        admin_ids = []
        if admin_ids_str:
            for admin_id in admin_ids_str.split(','):
                try:
                    admin_ids.append(int(admin_id.strip()))
                except ValueError:
                    print(f'Предупреждение: некорректный ID администратора: {admin_id}')
        redis_host = os.getenv('REDIS_HOST', 'localhost')
        redis_port = int(os.getenv('REDIS_PORT', 6379))
        redis_db = int(os.getenv('REDIS_DB', 0))
        redis_password = os.getenv('REDIS_PASSWORD', 735812)
        return cls(
            token=token,
            admin_ids=admin_ids,
            logging_level=os.getenv('LOGGING_LEVEL','INFO'),
            max_message_len=int(os.getenv('MAX_MESSAGE_LEN','4000')),
            api_key=api_key,
            min_message_len = int(os.getenv('MIN_MESSAGE_LEN','20')),
            redis_host=redis_host,
            redis_port=redis_port,
            redis_db=redis_db,
            redis_password=redis_password,
            cache_ttl=int(os.getenv('CACHE_TTL', 86400)),
            cache_prefix=os.getenv('CACHE_PREFIX', 'llm_cache'),
            llm_timeout=int(os.getenv('LLM_TIMEOUT', '300')),
            proxy_url = os.getenv(
                    'PROXY_URL',
                    'http://jH4Ld4:eL6kom@200.71.126.196:9761'
                )
        )

try:
    config = BotConfig.from_env()
except ValueError as e:
    print(f'Ошибка загрузки конфигурации: {e}')
    exit(1)