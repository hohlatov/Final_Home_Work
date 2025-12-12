import json
import redis
from functools import wraps
from typing import Optional
from fastapi import Request

# Подключение к Redis (по умолчанию: localhost:6379)
redis_client = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True)

def cache_get(key: str) -> Optional[dict]:
    try:
        data = redis_client.get(key)
        return json.loads(data) if data else None
    except Exception:
        return None

def cache_set(key: str, value, expire: int = 300):  # 5 минут
    try:
        redis_client.setex(key, expire, json.dumps(value, default=str))
    except Exception:
        pass  # игнорируем ошибки кеша

def cache_key_from_request(request: Request) -> str:
    # Уникальный ключ: путь + query-параметры
    query = "&".join([f"{k}={v}" for k, v in sorted(request.query_params.items())])
    return f"cache:{request.method}:{request.url.path}?{query}" if query else f"cache:{request.method}:{request.url.path}"