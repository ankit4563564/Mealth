"""/api/v1/auth: one-time-code sign-in, token refresh, logout and account recovery."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.auth import CurrentAuth, client_ip_hash
from app.api.deps import DbSession, Resources
from app.core.errors import ErrorResponse
from app.modules.auth import service
from app.modules.auth.schemas import (
    OtpRequest,
    OtpRequestResponse,
    OtpVerifyRequest,
    RecoveryRequest,
    RefreshRequest,
    SignInResponse,
    TokenPair,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_ERRORS: dict[int | str, dict[str, object]] = {
    400: {"model": ErrorResponse},
    401: {"model": ErrorResponse},
    429: {"model": ErrorResponse, "description": "Rate limited; see Retry-After"},
}


@router.post(
    "/otp/request",
    response_model=OtpRequestResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={**_ERRORS, 503: {"model": ErrorResponse}},
    summary="Send a sign-in code to a phone number or email address",
)
async def request_otp(
    body: OtpRequest, request: Request, session: DbSession, resources: Resources
) -> OtpRequestResponse:
    """Creates an account on first verification; the response never reveals whether an
    account already exists. The code is never returned by the API."""
    return await service.request_otp(
        session, resources, body.identifier, client_ip_hash(request, resources.settings)
    )


@router.post(
    "/otp/verify",
    response_model=SignInResponse,
    responses=_ERRORS,
    summary="Verify a sign-in code and start a device session",
)
async def verify_otp(
    body: OtpVerifyRequest, request: Request, session: DbSession, resources: Resources
) -> SignInResponse:
    return await service.verify_otp(
        session,
        resources,
        challenge_id=body.challenge_id,
        code=body.code,
        device=body.device,
        ip_hash=client_ip_hash(request, resources.settings),
    )


@router.post(
    "/token/refresh",
    response_model=TokenPair,
    responses=_ERRORS,
    summary="Exchange a refresh token for a new token pair (rotation)",
)
async def refresh(
    body: RefreshRequest, request: Request, session: DbSession, resources: Resources
) -> TokenPair:
    return await service.refresh_tokens(
        session, resources, body.refresh_token, client_ip_hash(request, resources.settings)
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}},
    summary="Sign out this device",
)
async def logout(auth: CurrentAuth, session: DbSession) -> Response:
    await service.logout(session, auth.user_id, auth.session_id, auth.ip_hash)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/recovery",
    response_model=SignInResponse,
    responses=_ERRORS,
    summary="Sign in with a recovery code; signs out every other device",
)
async def recover(
    body: RecoveryRequest, request: Request, session: DbSession, resources: Resources
) -> SignInResponse:
    return await service.recover_account(
        session,
        resources,
        raw_identifier=body.identifier,
        recovery_code=body.recovery_code,
        device=body.device,
        ip_hash=client_ip_hash(request, resources.settings),
    )
