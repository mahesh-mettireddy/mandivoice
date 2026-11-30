"""Explicit-intent checks in code (MV-02, MV-03). The model proposes an action; these rules decide whether the user's
current words actually ask for it. They never add authority: every write still needs the user's tap on an approval card.

Patterns cover English, Hindi and Telugu, the three interface languages. Text is matched after casefold.
"""
from __future__ import annotations

import re

SEARCH = re.compile(
    r"\b(find|search|show|look(?:ing)? for|locate|get me|any|available|nearby)\b.{0,40}\b(sellers?|listings?|suppliers?|growers?|farmers?)\b"
    r"|\b(sellers?|listings?)\b.{0,30}\b(find|near|nearby|available)\b|\bwho (?:sells|is selling|has)\b"
    r"|\b(?:where|(?:available\s+)?places?)\b.{0,30}\b(?:buy|purchase)\b"
    r"|विक्रेता|बेचने वाले|बेचने वाला|ढूंढ|ढूँढ|అమ్మేవాళ్|అమ్మకందారు|వెతుక")
CROP_CORRECTION = re.compile(r"\b(?:i (?:asked|meant|said)(?: for)?)\s+(.+?)(?:\s*[,;]\s*|\s+)(?:but\s+)?you\s+(?:provided|gave|showed|searched for)\b", re.IGNORECASE)
BULK_DISCOUNT = re.compile(r"\bdiscounts?\b.{0,45}\bbulk\b|\bbulk\b.{0,45}\bdiscounts?\b", re.IGNORECASE)
BUY_QUANTITY = re.compile(r"\b(?:i|we)\s+(?:want|need)(?:\s+to\s+buy)?\s+([^.!?;,]+)", re.IGNORECASE)
SELL = re.compile(r"\bsell(?!er)|\bselling\b|बेच|बिक्री|అమ్మ(?!ేవాళ్|కందారు)")
BUY = re.compile(r"\bbuy|\bneed|\bwant\b|purchase|खरीद|चाहिए|चाहिये|కావాలి|కొన")
PRICE = re.compile(r"price|rate|cost|bhav|bhaav|मंडी|भाव|रेट|दाम|कीमत|ధర|రేటు|రేట్")
HISTORY = re.compile(r"history|my deals|my trades|receipt|past deals|completed deals|सौदे|रसीद|ఒప్పంద|రసీదు")
NEGOTIATE = re.compile(r"counter|accept|agree|cancel|offer|proposal|जवाबी|प्रस्ताव|स्वीकार|रद्द|ఆఫర్|అంగీకర|రద్దు|ప్రతి")

REQUIREMENT = re.compile(r"\b(post|publish|create|add|save|make)\b.{0,30}\b(requirement|buying need|need|request)\b|requirement|आवश्यकता|ज़रूरत|అవసరం")
PUBLISH = re.compile(r"\b(publish|post it|post this|list it|go ahead|confirm|yes|yeah|ok|okay|sure|do it|approve)\b|\bsend (?:it|this)\b|पब्लिश|प्रकाशित|भेज|हाँ|हां|ठीक है|ప్రచురించ|పంపు|అవును|సరే")
OFFER = re.compile(r"\boffer|\bbid\b|\bpay\b|\bbuy at\b|प्रस्ताव|ऑफर|ఆఫర్")
COUNTER = re.compile(r"counter|जवाबी|ప్రతి ఆఫర్|ప్రతి-ఆఫర్|ప్రతిపాదన")
ACCEPT = re.compile(r"accept|agree|deal\b|स्वीकार|मंज़ूर|मंजूर|पक्का|ठीक है|అంగీకర|ఒప్పుకు|సరే")
CANCEL = re.compile(r"cancel|withdraw|रद्द|वापस|రద్దు|ఉపసంహర")

# a continuing answer to the agent's own question (price, unit, quantity, crop, place)
FOLLOW_UP_SLOTS = {"price", "price_unit", "quantity", "commodity", "location"}


def classify(text: str) -> str:
    """Goal chosen from the current words only: history, negotiate, buy (including seller search), sell, price, other."""
    t = (text or "").casefold()
    if HISTORY.search(t):
        return "history"
    if NEGOTIATE.search(t) and not SEARCH.search(t):
        return "negotiate"
    if SEARCH.search(t):
        return "buy"
    if SELL.search(t):
        return "sell"
    if BUY.search(t):
        return "buy"
    if PRICE.search(t):
        return "price"
    return "other"


def explicit_ok(action: str, text: str, *, goal_state: str | None, awaiting: str | None, new_values: bool, done: list[str]) -> bool:
    """True when the current turn really asks for `action`. Read-only actions are always allowed."""
    t = (text or "").casefold()
    if action == "create_listing":
        return bool(SELL.search(t)) or (goal_state == "sell" and (awaiting in FOLLOW_UP_SLOTS or new_values))
    if action == "publish_listing":
        return "create_listing" in done or bool(PUBLISH.search(t)) or (goal_state == "sell" and new_values)
    if action == "create_purchase_requirement":
        return bool(REQUIREMENT.search(t))
    if action == "publish_requirement":
        return "create_purchase_requirement" in done or bool(PUBLISH.search(t) and goal_state == "buy")
    if action == "draft_offer":
        return bool(OFFER.search(t)) or (goal_state == "negotiate" and new_values)
    if action == "submit_offer":
        return "draft_offer" in done or bool(PUBLISH.search(t))
    if action == "submit_counteroffer":
        return bool(COUNTER.search(t))
    if action == "prepare_trade":
        return bool(ACCEPT.search(t))
    if action == "cancel_pending_trade":
        return bool(CANCEL.search(t))
    return True
