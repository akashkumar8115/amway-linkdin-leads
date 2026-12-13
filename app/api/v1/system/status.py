"""System status endpoint."""
from typing import Any
from fastapi import APIRouter

router = APIRouter(tags=["system"])

@router.get("/system/status")
def system_status() -> dict[str, Any]:
    return {
        "api": "online",
        "storage": "local_sqlite",
        "agent": "not_registered",
        "external_actions": "manual_user_controlled",
    }
