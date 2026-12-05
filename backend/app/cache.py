import hashlib
import json
import logging
import secrets
import time
from contextlib import contextmanager
from typing import Callable
from redis import Redis
from redis.exceptions import RedisError
from .config import settings

logger = logging.getLogger(__name__)
redis_client = Redis.from_url(
    settings.redis_url, decode_responses=True, socket_connect_timeout=0.4, socket_timeout=0.8
)
UNLOCK = "if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end"


def cached_resources(params: dict, loader: Callable) -> dict:
    key = None
    try:
        generation = redis_client.get("campushub:resource:generation") or "0"
        digest = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        key = f"campushub:resources:{generation}:{digest}"
        value = redis_client.get(key)
        if value:
            redis_client.incr("campushub:cache:hits")
            return json.loads(value)
        redis_client.incr("campushub:cache:misses")
    except (RedisError, ValueError):
        key = None
    result = loader()
    if key is not None:
        try:
            redis_client.setex(key, settings.cache_ttl, json.dumps(result))
        except RedisError:
            logger.warning("Resource cache write unavailable")
    return result


def invalidate_resources() -> None:
    try:
        redis_client.incr("campushub:resource:generation")
    except RedisError:
        logger.warning("Resource cache invalidation unavailable; entries expire by TTL")


def cache_metrics() -> dict:
    try:
        hits, misses, generation = redis_client.mget(
            "campushub:cache:hits", "campushub:cache:misses", "campushub:resource:generation"
        )
        hits, misses = int(hits or 0), int(misses or 0)
        return {
            "available": True,
            "hits": hits,
            "misses": misses,
            "hit_rate": hits / max(hits + misses, 1),
            "generation": int(generation or 0),
        }
    except RedisError:
        return {"available": False, "hits": 0, "misses": 0, "hit_rate": 0, "generation": None}


@contextmanager
def resource_lock(resource_id: int):
    """Redis lease reduces contention; PG row/exclusion locks guarantee correctness."""
    key = f"campushub:lock:resource:{resource_id}"
    token = secrets.token_hex(16)
    acquired = False
    try:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if redis_client.set(key, token, nx=True, ex=15):
                acquired = True
                break
            time.sleep(0.025)
    except RedisError:
        pass
    try:
        yield
    finally:
        if acquired:
            try:
                redis_client.eval(UNLOCK, 1, key, token)
            except RedisError:
                logger.warning("Redis lock release unavailable; lease expires")


def store_booking_state(booking: dict) -> None:
    try:
        redis_client.setex(f"campushub:booking:{booking['id']}", 3600, json.dumps(booking))
    except RedisError:
        pass
