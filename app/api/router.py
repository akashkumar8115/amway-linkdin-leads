"""Single versioned API entrypoint for all resource routers."""
from fastapi import APIRouter

api_router = APIRouter(prefix="/api/v1")
