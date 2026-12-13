"""Aggregates versioned resource endpoint routers."""
from fastapi import APIRouter
from app.api.v1.system.status import router as system_status_router

v1_router = APIRouter()
v1_router.include_router(system_status_router)
