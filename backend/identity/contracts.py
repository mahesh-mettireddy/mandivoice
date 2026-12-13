"""Identity input boundaries. A declared place cannot claim directory provenance."""

import unicodedata
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, Field, SecretStr, StrictBool, StringConstraints, field_validator, model_validator

from shared.core import Body


def _text(value: str) -> str:
    if any(unicodedata.category(c) in {"Cc", "Cs"} or c in "\u202a\u202b\u202d\u202e" for c in value):
        raise ValueError("invalid_text")
    return unicodedata.normalize("NFC", value)


Language = Literal["en", "te", "hi"]
Pin = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{5}$", strict=True)]
PlaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=90), AfterValidator(_text)
]
Display = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64), AfterValidator(_text)
]
Commodity = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50), AfterValidator(_text)
]
Style = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), AfterValidator(_text)
]


class PinLookup(Body):
    pin: Pin


class Place(PinLookup):
    office_name: PlaceName
    district: PlaceName
    state: PlaceName


class Declaration(Place):
    confirmed: Annotated[bool, Field(strict=True)]

    @field_validator("confirmed")
    @classmethod
    def explicitly_confirmed(cls, value: bool) -> bool:
        if not value:
            raise ValueError("unconfirmed_locality")
        return value


class Locality(Place):
    id: UUID
    source_version: str


class Localities(Body):
    items: list[Locality]
    next_cursor: UUID | None = None


class Credentials(Body):
    username: Annotated[str, Field(min_length=3, max_length=48)]
    password: SecretStr

    @field_validator("username")
    @classmethod
    def account_name(cls, raw: str) -> str:
        name = unicodedata.normalize("NFKC", raw.strip()).casefold()
        if (
            not 3 <= len(name) <= 48
            or not name[0].isalnum()
            or any(not (c.isalnum() or unicodedata.category(c).startswith("M") or c in "._-") for c in name)
        ):
            raise ValueError("invalid_username")
        return name

    @field_validator("password")
    @classmethod
    def password_size(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if not 8 <= len(raw) <= 128 or not raw.strip():
            raise ValueError("invalid_password_length")
        return value


class Registration(Credentials):
    display_name: Display
    role: Literal["BUYER", "SELLER"]
    language: Language
    locality_id: UUID | None = None
    declared_locality: Declaration | None = None

    @model_validator(mode="after")
    def confirmed_place(self) -> Self:
        if (self.locality_id is None) == (self.declared_locality is None):
            raise ValueError("select_one_locality")
        if self.username == "admin":
            raise ValueError("reserved_username")
        return self


class Preferences(Body):
    produce_at_registered_locality: StrictBool | None = None
    produce_pickup_mode: Literal["BUYER_PICKUP","SELLER_DELIVERY","BOTH"] | None = None
    business_name: PlaceName | None = None
    commodities: list[Commodity] | None = Field(default=None, max_length=25)
    communication_style: Style | None = None

    @field_validator("commodities")
    @classmethod
    def no_duplicates(cls, values: list[str] | None) -> list[str] | None:
        if values and len({x.casefold() for x in values}) < len(values):
            raise ValueError("duplicate_commodity")
        return values


class ProfilePatch(Preferences):
    display_name: Display | None = None
    language: Language | None = None
    locality_id: UUID | None = None
    declared_locality: Declaration | None = None

    @model_validator(mode="after")
    def patch_semantics(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("empty_patch")
        for k in self.model_fields_set - Preferences.model_fields.keys():
            if getattr(self, k) is None:
                raise ValueError("required_value")
        if self.locality_id and self.declared_locality:
            raise ValueError("select_one_locality")
        return self


class Update(Body):
    expected_version: int = Field(strict=True, ge=1, le=2_147_483_647)
    patch: ProfilePatch


class Me(Body):
    id: UUID
    user_id: UUID
    username: str
    role: Literal["BUYER", "SELLER", "ADMIN"]
    display_name: Display
    language: Language
    locality_id: UUID
    locality: Locality
    preferences: Preferences
    version: int
    csrf: str
