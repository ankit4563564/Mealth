"""Contact identifiers (phone numbers and email addresses) used for sign-in.

Identifiers are normalised, then stored only as a keyed hash (for lookup) and a masked
form (for display). The plaintext is used transiently to deliver a code and is never
persisted or logged.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import phonenumbers
from email_validator import EmailNotValidError, validate_email

from app.core.security import keyed_hash, mask_email, mask_phone


class IdentifierKind(StrEnum):
    PHONE = "phone"
    EMAIL = "email"


class InvalidIdentifierError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Identifier:
    kind: IdentifierKind
    normalized: str  # E.164 phone number or lower-cased email address

    @property
    def masked(self) -> str:
        return (
            mask_phone(self.normalized)
            if self.kind is IdentifierKind.PHONE
            else mask_email(self.normalized)
        )

    def lookup_hash(self, pepper: str) -> str:
        return keyed_hash(pepper, "identifier", f"{self.kind.value}:{self.normalized}")


def parse_identifier(raw: str, *, default_region: str) -> Identifier:
    value = raw.strip()
    if not value or len(value) > 254:
        raise InvalidIdentifierError("Enter a phone number or email address.")
    if "@" in value:
        try:
            result = validate_email(value, check_deliverability=False)
        except EmailNotValidError as exc:
            raise InvalidIdentifierError("Enter a valid email address.") from exc
        return Identifier(IdentifierKind.EMAIL, result.normalized.lower())
    try:
        number = phonenumbers.parse(value, default_region.upper())
    except phonenumbers.NumberParseException as exc:
        raise InvalidIdentifierError("Enter a valid phone number.") from exc
    if not phonenumbers.is_valid_number(number):
        raise InvalidIdentifierError("Enter a valid phone number.")
    return Identifier(
        IdentifierKind.PHONE,
        phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164),
    )
