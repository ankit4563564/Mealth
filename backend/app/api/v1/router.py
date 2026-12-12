"""Aggregates all v1 routers. Feature modules register their routers here."""

from fastapi import APIRouter

from app.api.v1 import auth, documents, families, health, invitations, users

API_V1_PREFIX = "/api/v1"

api_router = APIRouter(prefix=API_V1_PREFIX)
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.users_router)
api_router.include_router(users.devices_router)
api_router.include_router(families.router)
api_router.include_router(invitations.family_invitations_router)
api_router.include_router(invitations.my_invitations_router)
api_router.include_router(documents.router)
