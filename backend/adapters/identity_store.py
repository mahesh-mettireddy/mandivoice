"""PostgreSQL identity persistence and Argon2id adapters."""

import secrets
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type

from identity.contracts import Declaration, Localities, Locality, Me, Place, Preferences, Registration, Update
from identity.service import Account
from shared.core import Fault, Principal, Uow, canonical, digest, require

DECLARED = "USER_DECLARED"


class ArgonPasswords:
    def __init__(self) -> None:
        self._hasher = PasswordHasher(type=Type.ID)
        self._dummy = self._hasher.hash(secrets.token_urlsafe(32))

    def hash(self, raw: str) -> str:
        return self._hasher.hash(raw)

    def matches(self, raw: str, encoded: str | None) -> bool:
        try:
            return self._hasher.verify(encoded or self._dummy, raw) and encoded is not None
        except (InvalidHashError, VerificationError):
            return False


class Directory:
    def __init__(self, u: Uow) -> None:
        self.u = u

    def lookup(self, pin: str, cursor: UUID | None = None) -> Localities:
        # Never publish a registration declaration in a directory response.
        rows = self.u.all(
            """SELECT id,pin,office_name,district,state,source_version FROM localities
               WHERE pin=:pin AND source_version<>:declared
                 AND (CAST(:cursor AS uuid) IS NULL OR id>:cursor)
               ORDER BY id LIMIT 101""",
            pin=pin,
            declared=DECLARED,
            cursor=cursor,
        )
        return Localities(
            items=[Locality(**r) for r in rows[:100]], next_cursor=rows[99]["id"] if len(rows) > 100 else None
        )

    def record(self, place: Place, version: str) -> UUID:
        data = place.model_dump(include=set(Place.model_fields))
        ref = digest(data)
        row = self.u.one(
            """INSERT INTO localities(pin,office_name,district,state,source_version,source_ref)
               VALUES (:pin,:office_name,:district,:state,:version,:ref)
               ON CONFLICT (source_version,source_ref) DO NOTHING RETURNING id""",
            **data,
            version=version,
            ref=ref,
        )
        if not row:
            row = self.u.one(
                "SELECT id FROM localities WHERE source_version=:version AND source_ref=:ref",
                version=version,
                ref=ref,
            )
        if row is None:
            raise Fault("LOCALITY_CONFLICT", 409)
        return UUID(str(row["id"]))

    def confirm(self, locality_id: UUID | None, place: Declaration | None) -> UUID:
        if locality_id is not None:
            require(
                self.u.one(
                    "SELECT 1 FROM localities WHERE id=:id AND source_version<>:declared",
                    id=locality_id,
                    declared=DECLARED,
                ),
                "INVALID_LOCALITY",
            )
            return locality_id
        if place is None:
            raise Fault("LOCALITY_REQUIRED")
        require(not self.lookup(place.pin).items, "SELECT_DIRECTORY_LOCALITY")
        return self.record(place, DECLARED)


class Users:
    def __init__(self, u: Uow) -> None:
        self.u = u

    def create(self, data: Registration, locality_id: UUID, password_hash: str) -> UUID:
        return self._create(
            data.username, password_hash, data.role, data.display_name, data.language, locality_id
        )

    def seed_admin(self, username: str, password_hash: str, locality_id: UUID) -> UUID:
        return self._create(username, password_hash, "ADMIN", "Administrator", "en", locality_id)

    def _create(
        self, username: str, password_hash: str, role: str, name: str, language: str, locality_id: UUID
    ) -> UUID:
        row = self.u.one(
            """INSERT INTO users(username,password_hash,role,enabled)
               VALUES (:name,:encoded,:role,TRUE) ON CONFLICT (username) DO NOTHING RETURNING id""",
            name=username,
            encoded=password_hash,
            role=role,
        )
        if row is None:
            raise Fault("USERNAME_UNAVAILABLE", 409)
        uid = UUID(str(row["id"]))
        self.u.run(
            """INSERT INTO profiles(user_id,display_name,language,locality_id,preferences,version)
               VALUES (:uid,:name,:language,:place,'{}',1)""",
            uid=uid,
            name=name,
            language=language,
            place=locality_id,
        )
        return uid

    def account(self, username: str) -> Account | None:
        row = self.u.one(
            "SELECT id AS user_id,password_hash,enabled FROM users WHERE username=:username",
            username=username,
        )
        return Account(**row) if row else None

    def profile(self, user_id: UUID, csrf: str) -> Me:
        row = self.u.one(
            """SELECT u.id,u.username,u.role,p.user_id,p.display_name,p.language,p.locality_id,
                      p.preferences,p.version,l.pin,l.office_name,l.district,l.state,l.source_version
               FROM users u JOIN profiles p ON p.user_id=u.id JOIN localities l ON l.id=p.locality_id
               WHERE u.id=:uid AND u.enabled""",
            uid=user_id,
        )
        if not row:
            raise Fault("AUTH_REQUIRED", 401)
        place = Locality(
            id=row["locality_id"],
            **{k: row.pop(k) for k in ("pin", "office_name", "district", "state", "source_version")},
        )
        return Me(**row, locality=place, csrf=csrf)

    def edit(self, user_id: UUID, data: Update, place_id: UUID | None) -> bool:
        delta = data.patch.model_dump(include=set(Preferences.model_fields), exclude_unset=True)
        if place_id is not None:
            # Consent for the previous address never follows the account to a new place.
            delta["produce_at_registered_locality"] = None
        return (
            self.u.run(
                """UPDATE profiles SET preferences=jsonb_strip_nulls(preferences || CAST(:patch AS jsonb)),
                      display_name=COALESCE(:name,display_name), language=COALESCE(:lang,language),
                      locality_id=COALESCE(:place,locality_id),version=version+1, updated_at=clock_timestamp()
               WHERE user_id=:uid AND version=:version""",
                uid=user_id,
                version=data.expected_version,
                patch=canonical(delta),
                name=data.patch.display_name,
                lang=data.patch.language,
                place=place_id,
            )
            == 1
        )


class Sessions:
    def __init__(self, u: Uow) -> None:
        self.u = u

    def issue(self, user_id: UUID, token_hash: str, csrf_hash: str, ttl_seconds: int) -> None:
        self.u.run(
            """INSERT INTO sessions(user_id,token_hash,csrf_hash,expires_at)
               VALUES (:uid,:token,:csrf,clock_timestamp()+make_interval(secs=>:ttl))""",
            uid=user_id,
            token=token_hash,
            csrf=csrf_hash,
            ttl=ttl_seconds,
        )

    def find(self, token_hash: str, csrf_hash: str) -> Principal | None:
        row = self.u.one(
            """SELECT s.user_id,s.id AS session_id,u.role
               FROM sessions s JOIN users u ON u.id=s.user_id
               WHERE s.token_hash=:token AND s.csrf_hash=:csrf AND s.revoked_at IS NULL
                 AND s.expires_at>clock_timestamp() AND u.enabled""",
            token=token_hash,
            csrf=csrf_hash,
        )
        return Principal(**row) if row else None

    def revoke(self, token_hash: str) -> None:
        self.u.run(
            "UPDATE sessions SET revoked_at=clock_timestamp(), updated_at=clock_timestamp() WHERE token_hash=:token AND revoked_at IS NULL",
            token=token_hash,
        )


def consume(u: Uow, scope: str, subject: str, limit: int) -> bool:
    """Count before verification in a separate short transaction, including failed logins."""
    if secrets.randbelow(128) == 0:
        # Do not retain obsolete pseudonymous IP or username buckets indefinitely.
        u.run("DELETE FROM auth_attempts WHERE started_at < clock_timestamp() - interval '24 hours'")
    result = u.one(
        """INSERT INTO auth_attempts(bucket,attempts,started_at) VALUES(:bucket,1,clock_timestamp())
           ON CONFLICT (bucket) DO UPDATE SET
              attempts=CASE WHEN auth_attempts.started_at<clock_timestamp()-interval '15 minutes'
                            THEN 1 ELSE auth_attempts.attempts+1 END,
              started_at=CASE WHEN auth_attempts.started_at<clock_timestamp()-interval '15 minutes'
                            THEN clock_timestamp() ELSE auth_attempts.started_at END
           RETURNING attempts""",
        bucket=digest([scope, subject]),
    )
    return bool(result and result["attempts"] <= limit)


def clear_failures(u: Uow, username: str) -> None:
    u.run("DELETE FROM auth_attempts WHERE bucket=:bucket", bucket=digest(["login-name", username]))
