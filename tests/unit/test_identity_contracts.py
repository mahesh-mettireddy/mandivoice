"""C03/C12 identity DTOs must be usable without infrastructure or secrets."""

from secrets import token_urlsafe
from uuid import uuid4

import pytest
from pydantic import ValidationError

from identity.contracts import Credentials, PinLookup, Registration, Update
from identity.service import check_csrf
from shared.core import Fault


def test_account_name_is_normalized_even_for_multilingual_accounts() -> None:
    value = token_urlsafe(12)
    for username, canonical in [("ＡＣＣＯＵＮＴ_१२", "account_१२"), ("తెలుగు", "తెలుగు"), ("किसान", "किसान")]:
        credentials = Credentials.model_validate({"username": username, "password": value})
        assert credentials.username == canonical
        assert value not in credentials.model_dump_json()
        assert value not in repr(credentials)
    with pytest.raises(ValidationError):
        Registration.model_validate(
            {
                "username": "ＡＤＭＩＮ",
                "password": value,
                "role": "BUYER",
                "display_name": "Example",
                "language": "en",
                "locality_id": uuid4(),
            }
        )


@pytest.mark.parametrize("pin", [123456, "012345", "९९९९९९", "9999990", "99999", "99999a", True])
def test_pin_is_an_explicit_six_digit_reference(pin: object) -> None:
    with pytest.raises(ValidationError):
        PinLookup.model_validate({"pin": pin})


def test_patch_omission_is_distinct_from_explicit_preference_removal() -> None:
    update = Update.model_validate(
        {"expected_version": 3, "patch": {"business_name": None, "language": "hi"}}
    )
    assert update.patch.model_dump(exclude_unset=True) == {"language": "hi", "business_name": None}
    for wrong in [True, "3", 3.0, 0, -1, 2**31]:
        with pytest.raises(ValidationError):
            Update.model_validate({"expected_version": wrong, "patch": {"language": "hi"}})


def test_csrf_rejects_missing_and_malformed_values() -> None:
    for cookie, submission in [
        ("", token_urlsafe(16)),
        (token_urlsafe(16), ""),
        (token_urlsafe(16), "अनधिकृत"),
    ]:
        with pytest.raises(Fault) as caught:
            check_csrf(cookie, submission)
        assert caught.value.status == 403
