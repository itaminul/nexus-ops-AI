import asyncio
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import settings
from src.core.database import engine
from src.core.rabbitmq import rabbitmq_manager
from src.core.redis import redis_client

# Import your modular routers (uncomment as you create each module)
# from src.modules.auth.router import router as auth_router
# from src.modules.tenants.router import router as tenants_router
# from src.modules.documents.router import router as documents_router
# from src.modules.rag.router import router as rag_router
# from src.modules.inventory.router import router as inventory_router


class ConnectionManager:
    """Manages active WebSocket connections keyed by '{tenant_id}:{user_id}'."""

    def __init__(self) -> None:
        self.active_connections: dict[str, list[WebSocket]] = {}

    async def connect(self, key: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.setdefault(key, []).append(websocket)

    def disconnect(self, key: str, websocket: WebSocket) -> None:
        if key in self.active_connections:
            self.active_connections[key].remove(websocket)
            if not self.active_connections[key]:
                del self.active_connections[key]

    async def send_personal_message(self, key: str, message: str) -> None:
        for connection in self.active_connections.get(key, []):
            await connection.send_text(message)


ws_manager = ConnectionManager()


async def redis_pubsub_listener() -> None:
    """Listens to Redis Pub/Sub channels and forwards events to connected WebSockets."""
    pubsub = redis_client.pubsub()
    await pubsub.psubscribe("nexus:notifications:*")
    try:
        async for message in pubsub.listen():
            if message["type"] == "pmessage":
                # Channel format: nexus:notifications:{tenant_id}:{user_id}
                channel: str = message["channel"]
                parts = channel.split(":")
                if len(parts) == 4:
                    user_key = f"{parts[2]}:{parts[3]}"
                    await ws_manager.send_personal_message(user_key, message["data"])
    except asyncio.CancelledError:
        await pubsub.punsubscribe("nexus:notifications:*")
        await pubsub.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- STARTUP ---
    # 1. Verify Redis connection
    await redis_client.ping()

    # 2. Connect RabbitMQ & declare durable queues
    await rabbitmq_manager.connect()

    # 3. Start background Redis Pub/Sub listener for WebSockets
    pubsub_task = asyncio.create_task(redis_pubsub_listener())

    yield

    # --- SHUTDOWN ---
    # 1. Cancel Pub/Sub background task
    pubsub_task.cancel()
    try:
        await pubsub_task
    except asyncio.CancelledError:
        pass

    # 2. Close RabbitMQ, Redis, and DB engine pools cleanly
    await rabbitmq_manager.close()
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(
    title=f"{settings.PROJECT_NAME} — Multi-Tenant Enterprise RAG & Operations Platform",
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
    lifespan=lifespan,
)

# CORS Middleware (adjust origins for your frontend in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str]:
    """Health check verifying API, Redis, and RabbitMQ readiness."""
    redis_ok = await redis_client.ping()
    rabbit_ok = (
        rabbitmq_manager.connection is not None
        and not rabbitmq_manager.connection.is_closed
    )
    return {
        "status": "healthy" if (redis_ok and rabbit_ok) else "degraded",
        "redis": "connected" if redis_ok else "disconnected",
        "rabbitmq": "connected" if rabbit_ok else "disconnected",
    }


@app.websocket("/ws/{tenant_id}/{user_id}")
async def websocket_endpoint(websocket: WebSocket, tenant_id: str, user_id: str) -> None:
    """Real-time notification socket for document ingestion and requisition alerts."""
    user_key = f"{tenant_id}:{user_id}"
    await ws_manager.connect(user_key, websocket)
    try:
        while True:
            # Keep connection alive; optionally handle client ping/messages
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        ws_manager.disconnect(user_key, websocket)


# Register Module Routers
# app.include_router(auth_router, prefix=f"{settings.API_V1_PREFIX}/auth", tags=["Auth"])
# app.include_router(tenants_router, prefix=f"{settings.API_V1_PREFIX}/tenants", tags=["Tenants"])
# app.include_router(documents_router, prefix=f"{settings.API_V1_PREFIX}/documents", tags=["Documents"])
# app.include_router(rag_router, prefix=f"{settings.API_V1_PREFIX}/rag", tags=["RAG Chat"])
# app.include_router(inventory_router, prefix=f"{settings.API_V1_PREFIX}/inventory", tags=["Inventory"])
