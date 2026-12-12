"""Request and response bodies for /api/v1/auth, /users and /devices."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DeviceInfo(_Strict):
    device_name: str = Field(min_length=1, max_length=100)
    platform: Literal["android", "ios", "web", "other"] = "android"
    app_version: str | None = Field(default=None, max_length=40)


class OtpRequest(_Strict):
    # A phone number (E.164, or national format for the default region) or an email.
    identifier: str = Field(min_length=3, max_length=254)


class OtpRequestResponse(BaseModel):
    challenge_id: uuid.UUID
    channel: Literal["phone", "email"]
    destination_masked: str
    expires_in_seconds: int
    resend_available_in_seconds: int


class OtpVerifyRequest(_Strict):
    challenge_id: uuid.UUID
    code: str = Field(pattern=r"^[0-9]{6,8}$")
    device: DeviceInfo


class TokenPair(BaseModel):
    access_token: str
    access_token_expires_at: datetime
    refresh_token: str
    refresh_token_expires_at: datetime
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105  # not a secret
    session_id: uuid.UUID


class SignInResponse(TokenPair):
    user_id: uuid.UUID
    is_new_user: bool
    needs_profile: bool


class RefreshRequest(_Strict):
    refresh_token: str = Field(min_length=20, max_length=200)


class RecoveryRequest(_Strict):
    identifier: str = Field(min_length=3, max_length=254)
    recovery_code: str = Field(min_length=12, max_length=20)
    device: DeviceInfo


class IdentityOut(BaseModel):
    kind: Literal["phone", "email"]
    masked: str
    verified_at: datetime


class UserOut(BaseModel):
    id: uuid.UUID
    display_name: str | None
    status: str
    active_family_id: uuid.UUID | None
    identities: list[IdentityOut]
    created_at: datetime


class UserUpdate(_Strict):
    display_name: str = Field(min_length=1, max_length=80)


class ActiveFamilyUpdate(_Strict):
    family_id: uuid.UUID | None


class RecoveryCodesResponse(BaseModel):
    codes: list[str]
    generated_at: datetime


class DeviceOut(BaseModel):
    id: uuid.UUID
    device_name: str
    platform: str
    app_version: str | None
    authenticated_at: datetime
    last_active_at: datetime
    created_at: datetime
    current: bool


class RevokedCount(BaseModel):
    revoked: int
