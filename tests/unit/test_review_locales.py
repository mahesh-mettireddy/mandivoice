"""Canonical read-back checks, with no audio or network claims."""
from datetime import UTC, datetime

import pytest

from authorization.readback import ACTIONS, CONSEQUENCES, PHRASES, speech_text
from shared.core import Fault

OFFER = dict(commodity="Tomato",buyer="Asha",seller="Vijay",qty_kg=37,rate_paise_per_kg=2051,
             total_paise=75887,terms_version=1,pickup="2031-01-03",pickup_mode="BUYER_PICKUP",
             expires_at="2031-01-03T18:30:00Z",terms_hash="omitted")
LISTING = dict(commodity="Tomato",ready_on="2031-01-03",available_until="2031-01-05T12:00:00Z",
               seller_name="Vijay",qty_kg=37,ask_rate_paise_per_kg=2051,divisible=True,office_name="Kurnool")
DEMAND = dict(commodity="Tomato",qty_kg=37,needed_by="2031-01-03",locality_scope={"mode":"ONLY","locality_ids":["omitted"]},
              localities=[dict(office_name="Kurnool",district="Kurnool",state="AP",pin="518001")],pickup_mode="BOTH")
TERMS = {
    "PUBLISH_LISTING":LISTING,
    "CLOSE_LISTING":dict(current=LISTING,cancelled_open_offers=2),
    "REPLACE_LISTING":dict(current=LISTING,replacement={**LISTING,"qty_kg":50},cancelled_open_offers=2),
    "RENEW_LISTING":dict(current=LISTING,available_until="2031-01-06T12:00:00Z"),
    "PUBLISH_DEMAND":DEMAND, "CLOSE_DEMAND":DEMAND,
    "SUBMIT_OFFER":OFFER, "WITHDRAW_OFFER":OFFER, "REJECT_OFFER":OFFER, "APPROVE_OFFER":OFFER,
    "COUNTER_OFFER":{**OFFER,"terms_version":2,"previous_terms":{**OFFER,"rate_paise_per_kg":2013,"total_paise":74481}},
    "PARTIAL_CONSENT":{**OFFER,"remaining_if_others_fail_kg":63},
}


@pytest.mark.parametrize("action",TERMS)
@pytest.mark.parametrize("index,locale,month,unit",[(0,"en","January","kilogram"),(1,"hi","जनवरी","किलो"),(2,"te","జనవరి","కిలో")])
def test_review_actions(action,index,locale,month,unit):
    assert TERMS.keys()==ACTIONS.keys()==CONSEQUENCES.keys()
    text=speech_text(dict(action_kind=action,canonical_payload=TERMS[action],
                          expires_at=datetime(2031,1,1,19,15,tzinfo=UTC)),locale)
    assert ACTIONS[action][index] in text and CONSEQUENCES[action][index] in text
    assert all(phrase in text for phrase in PHRASES[locale])
    assert "omitted" not in text and "2031-" not in text and len(text)<=2000
    assert f"3 {month} 2031" in text and f"2 {month} 2031 00:45:00" in text
    if "DEMAND" in action:
        assert "Kurnool" in text and "518001" in text
    else:
        assert unit in text and "Vijay" in text and "51" in text
    if "OFFER" in action or action=="PARTIAL_CONSENT":
        assert "Asha" in text and "758" in text and "87" in text and f"4 {month} 2031 00:00:00" in text
    if action=="COUNTER_OFFER":
        assert "744" in text and "81" in text
    if action=="PARTIAL_CONSENT":
        assert "63" in text


@pytest.mark.parametrize("payload",[{"unknown_term":42},{"pickup":"32 January"},{"expires_at":"2031-01-01T13:00:00"}])
def test_unsupported_terms_require_manual_review(payload):
    with pytest.raises(Fault,match="MANUAL_REVIEW_REQUIRED"):
        speech_text(dict(action_kind="SUBMIT_OFFER",canonical_payload=payload))
