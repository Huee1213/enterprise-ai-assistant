"""API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import agent_config, audit, auth, chat, health, knowledge, mcp, users

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(agent_config.router)
api_v1_router.include_router(mcp.router)
api_v1_router.include_router(audit.router)
