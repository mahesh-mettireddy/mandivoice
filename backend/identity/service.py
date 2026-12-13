"""M01 application policies. Passwords, directory and records come from scoped ports."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from identity.contracts import Credentials, Declaration, Localities, Me, Registration, Update
from shared.core import Fault, Principal, require


class Passwords(Protocol):
    def hash(self, raw: str) -> str: ...
    def matches(self, raw: str, encoded: str | None) -> bool: ...


@dataclass(frozen=True)
class Account:
    user_id: UUID
    password_hash: str
    enabled: bool


class LocationLookupPort(Protocol):
    def lookup(self, pin: str, cursor: UUID | None = None) -> Localities: ...
    def confirm(self, locality_id: UUID | None, place: Declaration | None) -> UUID: ...


class UserRepo(Protocol):
    def create(self, data: Registration, locality_id: UUID, password_hash: str) -> UUID: ...
    def account(self, username: str) -> Account | None: ...
    def profile(self, user_id: UUID, csrf: str) -> Me: ...
    def edit(self, user_id: UUID, data: Update, place_id: UUID | None) -> bool: ...


class SessionRepo(Protocol):
    def issue(self, user_id: UUID, token_hash: str, csrf_hash: str, ttl_seconds: int) -> None: ...
    def find(self, token_hash: str, csrf_hash: str) -> Principal | None: ...
    def revoke(self, token_hash: str) -> None: ...


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _csrf(token: str) -> str:
    # Domain-separated, reproducible on reload. The HttpOnly cookie stays server-side.
    return _sha("mandivoice.csrf.v1:" + token)


def check_csrf(token: str, submitted: str) -> None:
    require(
        token and submitted and hmac.compare_digest(_csrf(token).encode(), submitted.encode()), "CSRF", 403
    )


def authenticate(sessions: SessionRepo, token: str) -> Principal:
    require(token and len(token) <= 128, "AUTH_REQUIRED", 401)
    principal = sessions.find(_sha(token), _sha(_csrf(token)))
    if principal is None:
        raise Fault("AUTH_REQUIRED", 401)
    return principal


def logout(sessions: SessionRepo, token: str) -> None:
    sessions.revoke(_sha(token))


@dataclass(frozen=True)
class Identity:
    users: UserRepo
    sessions: SessionRepo
    locations: LocationLookupPort
    passwords: Passwords
    ttl: int

    def _switch(self, user_id: UUID, old_token: str | None) -> tuple[Me, str]:
        if old_token:
            logout(self.sessions, old_token)
        token = secrets.token_urlsafe(32)
        csrf = _csrf(token)
        self.sessions.issue(user_id, _sha(token), _sha(csrf), self.ttl)
        return self.users.profile(user_id, csrf), token

    def register(self, data: Registration, old_token: str | None) -> tuple[Me, str]:
        place = self.locations.confirm(data.locality_id, data.declared_locality)
        encoded = self.passwords.hash(data.password.get_secret_value())
        user_id = self.users.create(data, place, encoded)
        return self._switch(user_id, old_token)

    def login(self, data: Credentials, old_token: str | None) -> tuple[Me, str]:
        row = self.users.account(data.username)
        ok = self.passwords.matches(data.password.get_secret_value(), row.password_hash if row else None)
        if row is None or not row.enabled or not ok:
            raise Fault("INVALID_CREDENTIALS", 401)
        return self._switch(row.user_id, old_token)

    def profile(self, principal: Principal, token: str) -> Me:
        return self.users.profile(principal.user_id, _csrf(token))

    def update_preferences(self, principal: Principal, data: Update, token: str) -> Me:
        patch = data.patch
        if {"produce_at_registered_locality", "produce_pickup_mode"} & patch.model_fields_set:
            require(principal.role == "SELLER", "SELLER_ONLY", 403)
        place = None
        if patch.locality_id or patch.declared_locality:
            require(not patch.produce_at_registered_locality, "CONFIRM_AFTER_LOCALITY_CHANGE")
            place = self.locations.confirm(patch.locality_id, patch.declared_locality)
        require(self.users.edit(principal.user_id, data, place), "STALE_PROFILE", 409)
        return self.profile(principal, token)
