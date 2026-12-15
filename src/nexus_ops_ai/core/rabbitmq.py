import json
from typing import Any
import aio_pika
from aio_pika.abc import AbstractRobustConnection, AbstractRobustChannel
from nexus_ops_ai.core.config import settings


class RabbitMQManager:
    def __init__(self) -> None:
        self.connection: AbstractRobustConnection | None = None
        self.channel: AbstractRobustChannel | None = None

    async def connect(self) -> None:
        self.connection = await aio_pika.connect_robust(settings.RABBITMQ_URL)
        self.channel = await self.connection.channel()
        # Ensure the queue exists and survives broker restarts
        await self.channel.declare_queue(
            settings.INGESTION_QUEUE_NAME,
            durable=True,
        )

    async def close(self) -> None:
        if self.channel:
            await self.channel.close()
        if self.connection:
            await self.connection.close()

    async def publish_job(self, payload: dict[str, Any]) -> None:
        if not self.channel:
            await self.connect()

        message = aio_pika.Message(
            body=json.dumps(payload).encode("utf-8"),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
        )
        await self.channel.default_exchange.publish(
            message,
            routing_key=settings.INGESTION_QUEUE_NAME,
        )


rabbitmq_manager = RabbitMQManager()
