"""API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import (
    agent_config,
    agents,
    api_keys,
    artifacts,
    audit,
    auth,
    chat,
    evals,
    folders,
    health,
    jobs,
    knowledge,
    mcp,
    openai_compat,
    prompts,
    usage,
    users,
    workspaces,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(workspaces.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(folders.router)
api_v1_router.include_router(artifacts.router)
api_v1_router.include_router(prompts.router)
api_v1_router.include_router(agents.router)
api_v1_router.include_router(agent_config.router)
api_v1_router.include_router(mcp.router)
api_v1_router.include_router(api_keys.router)
api_v1_router.include_router(openai_compat.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(evals.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(usage.router)
