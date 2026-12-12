"""One-time-code delivery behind a replaceable interface.

* ``DevelopmentOtpSender`` — prints codes to the API console; refused outside local/test.
* ``WebhookOtpSender`` — POSTs an HMAC-signed JSON request to an HTTPS endpoint that owns
  the SMS/email vendor integration (see docs/security/OTP_DELIVERY.md).
* ``RecordingOtpSender`` — keeps codes in memory for automated tests.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

import httpx2

from app.core.config import Environment, OtpProvider, Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OtpMessage:
    channel: str  # "phone" | "email"
    destination: str  # E.164 number or email address
    code: str
    purpose: str  # "sign_in"
    expires_in_seconds: int


class OtpDeliveryError(Exception):
    """The provider could not accept the message. Never contains the code."""


class OtpSender(Protocol):
    async def send(self, message: OtpMessage) -> None: ...


class DevelopmentOtpSender:
    """Local development only: writes the code to the API log so a developer can sign in.

    Settings validation makes this provider impossible to enable in staging/production.
    """

    def __init__(self, environment: Environment) -> None:
        if environment not in {Environment.LOCAL, Environment.TEST}:
            raise RuntimeError("DevelopmentOtpSender is only allowed in local/test")

    async def send(self, message: OtpMessage) -> None:
        logger.warning(
            "DEVELOPMENT OTP (never enabled in production): code %s for %s",
            message.code,
            message.channel,
        )


@dataclass
class RecordingOtpSender:
    """Test double that records every message."""

    messages: list[OtpMessage] = field(default_factory=list)
    fail: bool = False

    async def send(self, message: OtpMessage) -> None:
        if self.fail:
            raise OtpDeliveryError("simulated provider failure")
        self.messages.append(message)

    def last_code(self) -> str:
        return self.messages[-1].code


class WebhookOtpSender:
    """Delegates delivery to an internal HTTPS service (e.g. one wrapping an SMS gateway).

    Body: {"channel", "destination", "code", "purpose", "expires_in_seconds"}.
    Header ``X-Mealth-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "<t>.<body>">``.
    """

    def __init__(self, url: str, secret: str, timeout_seconds: float = 5.0) -> None:
        self._url = url
        self._secret = secret.encode()
        self._timeout = timeout_seconds

    async def send(self, message: OtpMessage) -> None:
        body = json.dumps(
            {
                "channel": message.channel,
                "destination": message.destination,
                "code": message.code,
                "purpose": message.purpose,
                "expires_in_seconds": message.expires_in_seconds,
            },
            separators=(",", ":"),
        )
        timestamp = str(int(time.time()))
        signature = hmac.new(
            self._secret, f"{timestamp}.{body}".encode(), hashlib.sha256
        ).hexdigest()
        try:
            async with httpx2.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    self._url,
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-Mealth-Signature": f"t={timestamp},v1={signature}",
                    },
                )
        except httpx2.HTTPError as exc:
            raise OtpDeliveryError(f"delivery request failed: {type(exc).__name__}") from exc
        if response.status_code >= 300:
            raise OtpDeliveryError(f"delivery rejected with HTTP {response.status_code}")


def build_otp_sender(settings: Settings) -> OtpSender:
    if settings.otp_provider is OtpProvider.WEBHOOK:
        assert settings.otp_webhook_url is not None  # noqa: S101  # validated in Settings
        assert settings.otp_webhook_secret is not None  # noqa: S101
        return WebhookOtpSender(
            str(settings.otp_webhook_url), settings.otp_webhook_secret.get_secret_value()
        )
    return DevelopmentOtpSender(settings.environment)
