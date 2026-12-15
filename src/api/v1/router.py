from fastapi import APIRouter
from src.nexus_ops_ai.modules.auth import  router as auth_router
api_router = APIRouter()
api_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
