from fastapi import APIRouter
from .v1.auth import router as auth_router
from .v1.profile import router as profile_router
from .v1.saved_evidence import router as saved_evidence_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(profile_router)
api_router.include_router(saved_evidence_router)

