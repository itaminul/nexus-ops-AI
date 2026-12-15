import json
from typing import Any
import redis.asyncio as aioredis

from nexus_ops_ai.core.config import settings

redis_client = aioredis.from_url(
    settings.REDIS_URL,
    encoding="utf-8",
    decode_responses=True,
)


async def get_redis() -> aioredis.Redis:
    return redis_client


async def publish_tenant_notification(
    tenant_id: str, user_id: str, event_type: str, payload: dict[str, Any]
) -> None:
    """Publishes a real-time event to a tenant/user Redis Pub/Sub channel."""
    channel = f"nexus:notifications:{tenant_id}:{user_id}"
    message = json.dumps({"event": event_type, "data": payload})
    await redis_client.publish(channel, message)
