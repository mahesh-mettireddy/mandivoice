"""M02/M03 contracts. Neither the model nor the agent receives a human decision capability."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Protocol, Self
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, model_validator

Locale = Literal["en", "hi", "te"]
TaskKind = Literal["GOAL", "PRODUCE_DRAFT", "QUOTE_BATCH"]
Error = Literal[
    "UNAVAILABLE",
    "RATE_LIMIT",
    "TIMEOUT",
    "INVALID_SCHEMA",
    "REFUSAL",
    "INVALID_INPUT",
    "INVALID_KEY",
    "QUOTA_EXHAUSTED",
    "MODEL_UNAVAILABLE",
]
PROMPT_VERSION = "wishu-v1"
Tool = Literal[
    "profile_read",
    "market_reference",
    "seller_draft_patch",
    "prepare_publish",
    "own_stock",
    "discover_demand",
    "compare_offer",
    "earnings",
    "offer_read",
    "prepare_counter",
    "prepare_reject",
    "inbox",
    "prepare_close",
    "prepare_replace",
    "prepare_renew",
    "goal_patch",
    "plan",
    "preview_recovery",
    "quote_batch_prepare",
    "quote_plan",
    "prepare_demand",
    "search_supply",
    "compare_expenses",
    "prepare_partial_consent",
    "prepare_offer",
    "prepare_withdraw",
    "goal_progress",
    "clone_goal",
    "prepare_agreement_review",
    "history",
]
COMMON = frozenset(
    {
        "profile_read",
        "market_reference",
        "inbox",
        "offer_read",
        "prepare_counter",
        "prepare_agreement_review",
        "history",
    }
)
ROLE_TOOLS = {
    "SELLER": COMMON
    | {
        "seller_draft_patch",
        "prepare_publish",
        "own_stock",
        "discover_demand",
        "compare_offer",
        "earnings",
        "prepare_reject",
        "prepare_close",
        "prepare_replace",
        "prepare_renew",
    },
    "BUYER": COMMON
    | {
        "goal_patch",
        "plan",
        "preview_recovery",
        "quote_batch_prepare",
        "quote_plan",
        "prepare_demand",
        "search_supply",
        "compare_expenses",
        "prepare_partial_consent",
        "prepare_offer",
        "prepare_withdraw",
        "goal_progress",
        "clone_goal",
    },
}


# Exclude pending tools from both provider prompts and execution.
PENDING_TOOLS: frozenset[str] = frozenset()
REGISTRY = {role: tools - PENDING_TOOLS for role, tools in ROLE_TOOLS.items()}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Task(Contract):
    kind: TaskKind
    id: UUID
    revision: Annotated[int, Field(strict=True, ge=1)]


class Selection(Contract):
    kind: Literal["LISTING", "OFFER", "AGREEMENT"]
    id: UUID
    version: Annotated[int, Field(strict=True, ge=1)] | None = None


class TurnRequest(Contract):
    client_turn_id: UUID
    conversation_id: UUID | None = None
    expected_generation: Annotated[int, Field(strict=True, ge=0)] | None = None
    task_ref: Task | None = None
    modality: Literal["TEXT", "AUDIO"]
    text: str | None = Field(default=None, max_length=4000)
    correction_of: UUID | None = None
    locale_hint: Locale | None = None
    ui_context: Selection | None = None
    request_id: UUID = Field(default_factory=uuid4)

    @model_validator(mode="after")
    def check_modality(self) -> Self:
        if self.modality == "TEXT" and not (self.text or "").strip():
            raise ValueError("Missing text")
        if self.modality == "AUDIO" and self.text is not None:
            raise ValueError("Ambiguous modality")
        return self


class Target(Contract):
    kind: Literal["GOAL", "PRODUCE_DRAFT", "QUOTE_BATCH", "LISTING", "OFFER", "AGREEMENT", "NONE"]
    id: UUID | None = None


class FieldPatch(Contract):
    field: Literal[
        "qty_kg",
        "rate_paise_per_kg",
        "budget_paise",
        "commodity",
        "allow_multiple",
        "divisible",
        "locality",
        "needed_by",
        "ready_on",
        "pickup",
        "status",
        "available_until",
        "expires_at",
        "budget_mode",
        "supplier_mode",
        "pickup_mode",
        "grade",
        "supplier",
    ]
    op: Literal["SET", "CLEAR"]
    source_quote: str = Field(min_length=1, max_length=240)
    target: Target
    proposed_value: StrictInt | StrictBool | str | None


class Ambiguity(Contract):
    field: str
    reason: str


class ModelInterpretation(Contract):
    intent: Literal[
        "INFORMATION", "CREATE_DRAFT", "PATCH_DRAFT", "PREVIEW", "PREPARE_REVIEW", "CLARIFY", "UNSUPPORTED"
    ]
    target: Target
    patches: list[FieldPatch] = Field(max_length=16)
    requested_tool: Tool | None
    ambiguity: Ambiguity | None


class PriorTurn(Contract):
    locale: Locale | None
    status: Literal["COMPLETED", "FAILED", "CANCELLED"]


class TaskContext(Contract):
    kind: TaskKind
    id: UUID
    revision: Annotated[int, Field(strict=True, ge=1)]
    lifecycle_state: str
    commodity_id: UUID | None = None
    commodity: str | None = None
    qty_kg: StrictInt | None = None
    rate_paise_per_kg: StrictInt | None = None
    budget_mode: str | None = None
    budget_paise: StrictInt | None = None
    locality: str | None = None
    locality_scope: str | None = None
    ready_on: str | None = None
    available_until: str | None = None
    needed_by: str | None = None
    pickup_mode: str | None = None
    grade_policy: str | None = None
    divisible: StrictBool | None = None
    allow_multiple: StrictBool | None = None
    missing_fields: list[str] = Field(default_factory=list, max_length=12)


class DiscussionTopic(Contract):
    outcome: Literal["INFORMATION", "DRAFT", "RECOMMENDATION", "APPROVAL_REQUIRED", "CLARIFICATION"]
    intent: str
    commodity_id: UUID | None = None
    commodity: str | None = None
    locality_id: UUID | None = None
    locality: str | None = None
    modal_paise_per_kg: StrictInt | None = None
    observed_on: str | None = None
    last_question: str | None = Field(default=None, max_length=400)


class TurnExchange(Contract):
    locale: Locale | None = None
    outcome: str
    user_said: str | None = Field(default=None, max_length=400)
    assistant_said: str | None = Field(default=None, max_length=400)
    commodity: str | None = None


class ModelRequest(Contract):
    version: Literal["wishu-v1"] = "wishu-v1"
    role: Literal["BUYER", "SELLER"]
    allowed_tools: list[str]
    locale: Locale
    transcript: str
    target: Target
    recent_statuses: list[PriorTurn] = Field(default_factory=list, max_length=4)
    communication_style: str | None = Field(default=None, max_length=100)
    task_context: TaskContext | None = None
    recent_topic: DiscussionTopic | None = None
    recent_exchanges: list[TurnExchange] = Field(default_factory=list, max_length=12)


class TranscriptResult(Contract):
    text: str = Field(min_length=1, max_length=4000)
    provider: str
    model: str | None = None
    locale: str | None = None
    mode: Literal["RECOGNIZED", "EDITED"]
    confidence: float | None = Field(default=None, ge=0, le=1)
    segment_count: int = Field(default=1, ge=1)
    raw_text: str | None = None
    status: Literal["OK"] = "OK"
    timing_ms: int | None = None


class AudioInput(Contract):
    data: bytes
    mime: str


class CanonicalSpeech(Contract):
    text: str = Field(min_length=1, max_length=2000)


class LanguageModelPort(Protocol):
    async def interpret(self, request: ModelRequest, deadline: float) -> ModelInterpretation: ...


class SpeechToTextPort(Protocol):
    async def transcribe(self, audio: AudioInput, locale: Locale, deadline: float) -> TranscriptResult: ...


class TextToSpeechPort(Protocol):
    async def synthesize(self, text: CanonicalSpeech, locale: Locale, deadline: float) -> bytes: ...


class TaskCard(Contract):
    kind: Literal["GOAL", "QUOTE_BATCH", "PRODUCE_DRAFT"]
    data: dict[str, Any]


class InfoCard(Contract):
    kind: Literal[
        "MARKET",
        "STOCK",
        "DEMAND",
        "SUPPLY",
        "PLAN",
        "OFFER",
        "RECEIPT",
        "PROFILE",
        "ACTIVITY",
        "HISTORY",
        "COMPARISON",
    ]
    data: dict[str, Any]


class ReviewCard(Contract):
    kind: Literal["REVIEW"] = "REVIEW"
    data: dict[str, Any]


class Answer(Contract):
    outcome: Literal[
        "INFORMATION",
        "CLARIFICATION",
        "RECOMMENDATION",
        "DRAFT",
        "APPROVAL_REQUIRED",
        "FAILED",
        "CANCELLED",
        "EXECUTION_STATUS",
    ]
    text: str
    task_ref: Task | None = None
    cards: list[Annotated[TaskCard | InfoCard | ReviewCard, Field(discriminator="kind")]] = Field(
        default_factory=list
    )
    proposal_id: UUID | None = None
    error_code: str | None = None
    transcript: str | None = None
    transcript_mode: str | None = None
    transcript_provider: str | None = None


class AgentTurnResult(Answer):
    client_turn_id: UUID
    generation: int
    request_id: UUID
    speech_status: Literal["AVAILABLE", "NOT_REQUESTED", "FAILED", "PENDING"] = "NOT_REQUESTED"


class ProviderError(Exception):
    def __init__(self, code: Error):
        super().__init__(code)
        self.code = code


class Clarify(Exception):
    """Safe typed clarification. Raw text is not an error message."""
