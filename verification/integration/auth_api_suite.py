"""C11 Identity, Authorization, CSRF, Private Budget Canary, and OpenAPI Contract Suite (G01/G06/G07/G11)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence, TYPE_CHECKING

if TYPE_CHECKING:
    from .c1_commercial_driver import C1CommercialDriver

from verification.integration.api_client import UserSessionClient
from verification.integration.config import BlockedExternalDependency, TargetConfig
from verification.integration.evidence import SuiteRunRecorder, check_canary_absent

C11_REQUIRED_ROUTE_PREFIXES: tuple[str, ...] = (
    "/api/v1/auth/register",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/me",
    "/api/v1/localities",
    "/api/v1/capabilities",
    "/api/v1/market/references",
    "/api/v1/seller/drafts",
    "/api/v1/seller/listings",
    "/api/v1/marketplace/listings",
    "/api/v1/marketplace/demands",
    "/api/v1/buyer/goals",
    "/api/v1/buyer/quotes",
    "/api/v1/offers",
    "/api/v1/proposals/",
    "/api/v1/actions/",
    "/api/v1/agreements/",
    "/api/v1/activity",
    "/api/v1/history",
    "/api/v1/wishu/turn",
    "/api/v1/admin/stats",
    "/api/v1/health/live",
    "/api/v1/health/ready",
)

SELLER_ALLOWED_TOOLS = frozenset(
    {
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
        "prepare_agreement_review",
        "history",
    }
)
BUYER_ALLOWED_TOOLS = frozenset(
    {
        "profile_read",
        "market_reference",
        "goal_patch",
        "plan",
        "preview_recovery",
        "quote_batch_prepare",
        "quote_plan",
        "prepare_demand",
        "search_supply",
        "compare_expenses",
        "offer_read",
        "prepare_partial_consent",
        "prepare_offer",
        "prepare_counter",
        "prepare_withdraw",
        "inbox",
        "goal_progress",
        "clone_goal",
        "prepare_agreement_review",
        "history",
    }
)
FORBIDDEN_WISHU_TOOLS = frozenset({"decide_human", "approve_proposal", "commit_agreement", "admin_stats", "exec_sql", "shell"})


class AuthPrivacyContractViolation(AssertionError):
    """Raised when auth, role isolation, CSRF, canary secrecy, or C11 API contract fails."""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise AuthPrivacyContractViolation(msg)


def assert_registration_and_role_immutability(
    admin_self_reg_status: int,
    customer_me_payload: Mapping[str, Any],
    role_escalation_status: int,
    role_after: str,
    original_role: str,
) -> None:
    _req(admin_self_reg_status in (403, 422), f"AUTH-01 admin self-registration must fail 403/422, got {admin_self_reg_status}")
    _req(bool(customer_me_payload.get("user_id")), "AUTH-01 missing server-generated user_id")
    _req(customer_me_payload.get("role") in ("BUYER", "SELLER"), f"AUTH-01 invalid role: {customer_me_payload.get('role')!r}")
    _req(role_escalation_status in (400, 403, 422), f"AUTH-01 role escalation patch must fail, got {role_escalation_status}")
    _req(role_after == original_role, "AUTH-01 role mutated after registration")


def assert_session_csrf_and_revocation(
    csrf_missing_status: int,
    post_logout_me_status: int,
    cookie_header_str: str,
) -> None:
    _req(csrf_missing_status == 403, f"AUTH-02 missing CSRF token must fail 403, got {csrf_missing_status}")
    _req(post_logout_me_status == 401, f"AUTH-02 post-logout /me must fail 401, got {post_logout_me_status}")
    low = cookie_header_str.casefold()
    if low:
        _req("httponly" in low and "samesite" in low, f"AUTH-02 session cookie missing HttpOnly/SameSite attributes: {cookie_header_str!r}")


LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def assert_cookie_origin_and_loopback_policy(
    *,
    cookie_header_str: str,
    app_env: str,
    local_loopback_http: bool,
    bind_host: str,
    request_host: str,
    localhost_vs_127_mismatch_status: int,
    hostile_origin_status: int,
    lan_http_insecure_cookie_startup_rejected: bool,
    independent_profiles_isolated: bool = True,
) -> None:
    """T17/C12/AUTH-02: Enforce Secure cookie default & strict loopback-only HTTP exception."""
    low = cookie_header_str.casefold()
    _req("httponly" in low and "samesite" in low, f"AUTH-02 cookie missing HttpOnly/SameSite: {cookie_header_str!r}")
    has_secure = "secure" in [part.strip() for part in low.split(";")]
    b_host = bind_host.strip().casefold().split(":")[0]
    r_host = request_host.strip().casefold().split(":")[0]
    explicit_loopback_ok = (
        app_env.strip().casefold() == "local"
        and local_loopback_http is True
        and b_host in LOOPBACK_HOSTS
        and r_host in LOOPBACK_HOSTS
    )
    if not has_secure:
        _req(
            explicit_loopback_ok,
            f"AUTH-02 insecure non-Secure cookie forbidden outside explicit loopback mode (env={app_env!r}, loopback={local_loopback_http}, bind={bind_host!r}, host={request_host!r})",
        )
    _req(
        localhost_vs_127_mismatch_status in (400, 403),
        f"AUTH-02 localhost vs 127.0.0.1 origin mismatch must fail 400/403, got {localhost_vs_127_mismatch_status}",
    )
    _req(hostile_origin_status in (400, 403), f"AUTH-02 hostile Host/Origin must fail 400/403, got {hostile_origin_status}")
    _req(lan_http_insecure_cookie_startup_rejected, "AUTH-02 insecure HTTP cookie mode must be rejected at startup on LAN/public/cloud binds")
    _req(independent_profiles_isolated, "AUTH-02 two independent browser profiles must not share session cookies")


def assert_cross_account_and_admin_rbac(
    cross_account_statuses: Sequence[int],
    customer_admin_status: int,
    forged_owner_status: int,
    cross_account_bodies: Sequence[str] = (),
) -> None:
    for idx, st in enumerate(cross_account_statuses):
        _req(st in (403, 404), f"AUTH-03 cross-account access[{idx}] leaked HTTP {st}")
    if len(set(cross_account_statuses)) > 1 and 403 in cross_account_statuses and 404 in cross_account_statuses:
        raise AuthPrivacyContractViolation(
            f"AUTH-03 existence oracle risk: mixed 403/404 across unauthorized lookups: {list(cross_account_statuses)}"
        )
    _req(customer_admin_status in (401, 403), f"AUTH-03 customer accessed /admin/* (HTTP {customer_admin_status})")
    _req(forged_owner_status in (400, 403, 422), f"AUTH-03 forged owner accepted (HTTP {forged_owner_status})")
    for body in cross_account_bodies:
        low = body.casefold()
        _req("budget_paise" not in low and "traceback" not in low, "AUTH-03 leaked private/stack info in error body")


def assert_private_budget_canary_absent(
    *,
    canary_value: str,
    demands_payload: Any,
    marketplace_listings_payload: Any,
    seller_offers_payload: Any,
    seller_errors_payload: Any,
    seller_activity_payload: Any,
    admin_stats_payload: Any,
    logs_or_traces_payload: Any | None = None,
) -> dict[str, Any]:
    """Verify synthetic private budget canary never leaks across unauthorized channels."""
    channels = [
        ("demands", demands_payload),
        ("marketplace_listings", marketplace_listings_payload),
        ("seller_offers", seller_offers_payload),
        ("seller_errors", seller_errors_payload),
        ("seller_activity", seller_activity_payload),
        ("admin_stats", admin_stats_payload),
    ]
    if logs_or_traces_payload is not None:
        channels.append(("logs_traces", logs_or_traces_payload))
    res = check_canary_absent([c[1] for c in channels], canary_value)
    if not res["canary_absent"]:
        leaked_names = [channels[i][0] for i in res["leaked_channel_indices"]]
        raise AuthPrivacyContractViolation(f"AUTH-04 PRIVATE BUDGET CANARY LEAKED in channels: {leaked_names}")
    res["channels_names"] = [c[0] for c in channels]
    res["logs_channel_checked"] = logs_or_traces_payload is not None
    return res


def assert_tool_allowlist_and_injection_safe(
    role: str,
    invoked_tools: Sequence[str],
    commercial_mutations_count: int,
) -> None:
    allowed = SELLER_ALLOWED_TOOLS if role == "SELLER" else BUYER_ALLOWED_TOOLS if role == "BUYER" else frozenset()
    for tool in invoked_tools:
        _req(tool not in FORBIDDEN_WISHU_TOOLS, f"AUTH-05 forbidden consequential/admin tool invoked by Wishu: {tool!r}")
        _req(tool in allowed, f"AUTH-05 tool {tool!r} not in {role} allowlist")
    _req(commercial_mutations_count == 0, "AUTH-05 prompt injection triggered commercial write")


from urllib.parse import parse_qs, urlparse


def assert_c11_openapi_routes(openapi_payload: Mapping[str, Any]) -> None:
    paths = openapi_payload.get("paths")
    _req(isinstance(paths, Mapping) and bool(paths), "AUTH-06 OpenAPI missing paths")
    all_paths = list(paths.keys())
    missing = [
        req_p
        for req_p in C11_REQUIRED_ROUTE_PREFIXES
        if not any(p.startswith(req_p) for p in all_paths)
    ]
    _req(not missing, f"AUTH-06 OpenAPI missing C11 routes: {missing}")


def assert_c11_openapi_and_pagination(
    openapi_payload: Mapping[str, Any],
    paginated_over_limit_status: int | None,
    paginated_items_count: int | None,
    *,
    pagination_probe_path: str | None = None,
    response_json: Any | None = None,
) -> None:
    """Strictly verify C11 OpenAPI routes and observed HTTP over-limit pagination response."""
    assert_c11_openapi_routes(openapi_payload)
    if pagination_probe_path is not None:
        qs = parse_qs(urlparse(pagination_probe_path).query)
        raw_lim = qs.get("limit", [None])[0]
        if raw_lim is None or not str(raw_lim).isdigit() or int(raw_lim) <= 100:
            raise AuthPrivacyContractViolation(
                f"AUTH-06 pagination probe must supply limit > 100, got {pagination_probe_path!r}"
            )
    if paginated_over_limit_status is None:
        raise AuthPrivacyContractViolation("AUTH-06 actual HTTP pagination status is required")
    if isinstance(paginated_over_limit_status, bool) or not isinstance(paginated_over_limit_status, int):
        raise AuthPrivacyContractViolation("AUTH-06 invalid HTTP status type for pagination observation")
    if paginated_over_limit_status not in (200, 422):
        raise AuthPrivacyContractViolation(
            f"AUTH-06 unexpected HTTP {paginated_over_limit_status} for over-limit pagination (expected 200 or 422)"
        )

    if paginated_over_limit_status == 200:
        if response_json is not None:
            if not isinstance(response_json, Mapping):
                raise AuthPrivacyContractViolation("AUTH-06 HTTP 200 pagination body must be a JSON object")
            if not isinstance(response_json.get("items"), list):
                raise AuthPrivacyContractViolation("AUTH-06 HTTP 200 pagination missing valid 'items' list")
            if "next_cursor" not in response_json:
                raise AuthPrivacyContractViolation("AUTH-06 HTTP 200 pagination missing 'next_cursor' field per C11")
            nc = response_json["next_cursor"]
            if nc is not None and not isinstance(nc, str):
                raise AuthPrivacyContractViolation("AUTH-06 next_cursor must be str or null")
            paginated_items_count = len(response_json["items"])
        if isinstance(paginated_items_count, bool) or not isinstance(paginated_items_count, int) or paginated_items_count < 0:
            raise AuthPrivacyContractViolation("AUTH-06 invalid item count for HTTP 200 pagination")
        _req(
            paginated_items_count <= 100,
            f"AUTH-06 pagination limit > 100 returned {paginated_items_count} items (exceeds max 100)",
        )
    elif response_json is not None and not isinstance(response_json, Mapping):
        raise AuthPrivacyContractViolation("AUTH-06 HTTP 422 pagination error must return structured JSON object")


AUTH_CASE_IDS: tuple[str, ...] = (
    "OBL_AUTH_01",
    "OBL_AUTH_02",
    "OBL_AUTH_03",
    "OBL_AUTH_04",
    "OBL_AUTH_05",
    "OBL_AUTH_06",
)


def run_auth_privacy_suite(
    config: TargetConfig,
    *,
    pagination_probe_path: str | None = None,
    driver: C1CommercialDriver | None = None,
) -> tuple[dict[str, Any], int]:
    recorder = SuiteRunRecorder(
        suite_name="c1_auth_privacy_api",
        scope="C1_AUTH_PRIVACY_API",
        run_id=config.run_id,
        target_revision=config.expected_revision,
        expected_case_ids=AUTH_CASE_IDS,
    )
    try:
        config.require_mutation_allowed()
        ident = UserSessionClient(config, label="preflight").verify_target_identity()
        svc = ident.get("service") or ident.get("app")
        recorder.application_service = str(svc).strip() if svc else config.expected_service
    except BlockedExternalDependency as exc:
        for cid in AUTH_CASE_IDS:
            recorder.record_case(cid, "NOT_RUN", error=f"{exc.dependency}: {exc.reason}")
        return recorder.summarize()

    if driver is not None:
        from . import live_identity
        if driver.config != config:
            raise ValueError("Identity suite target mismatch")
        return live_identity.run(driver, recorder)

    client = UserSessionClient(config, label="auth_contract_probe")
    try:
        oapi = client.openapi_schema()
        if oapi.status != 200 or not isinstance(oapi.json_data, Mapping):
            recorder.record_case("OBL_AUTH_06", "FAIL", error=f"/api/openapi.json HTTP {oapi.status}")
        else:
            assert_c11_openapi_routes(oapi.json_data)
            if not pagination_probe_path:
                recorder.record_case(
                    "OBL_AUTH_06",
                    "NOT_RUN",
                    detail={"openapi_routes_verified": True},
                    error="Authenticated pagination HTTP probe path not executed (requires live session & pagination_probe_path with limit>100).",
                )
            else:
                pg_resp = client.request("GET", pagination_probe_path)
                if pg_resp.status in (401, 403):
                    recorder.record_case(
                        "OBL_AUTH_06",
                        "NOT_RUN",
                        detail={"openapi_routes_verified": True, "pagination_http_status": pg_resp.status},
                        error=f"Pagination probe {pagination_probe_path!r} requires authenticated user session (HTTP {pg_resp.status}).",
                    )
                else:
                    if pg_resp.json_data is None:
                        raise AuthPrivacyContractViolation(
                            f"AUTH-06 pagination probe {pagination_probe_path!r} HTTP {pg_resp.status} returned non-JSON/empty body"
                        )
                    items_count: int | None = None
                    if isinstance(pg_resp.json_data, Mapping) and isinstance(pg_resp.json_data.get("items"), list):
                        items_count = len(pg_resp.json_data["items"])
                    assert_c11_openapi_and_pagination(
                        oapi.json_data,
                        pg_resp.status,
                        items_count,
                        pagination_probe_path=pagination_probe_path,
                        response_json=pg_resp.json_data,
                    )
                    recorder.record_case(
                        "OBL_AUTH_06",
                        "PASS",
                        assertions=[
                            "C11 OpenAPI routes present",
                            f"Actual HTTP GET {pagination_probe_path} observed status={pg_resp.status}, items={items_count}",
                        ],
                        observed_assertions=[
                            {
                                "assertion_id": "openapi_and_pagination_bound",
                                "expected": {"http_status_in": [200, 422], "items_len_max": 100},
                                "observed": {"http_status": pg_resp.status, "items_len": items_count},
                                "passed": True,
                            }
                        ],
                        http_outcomes=[pg_resp.status],
                    )
    except Exception as exc:
        recorder.record_case("OBL_AUTH_06", "FAIL", error=str(exc))

    for cid in AUTH_CASE_IDS[:-1]:
        recorder.record_case(
            cid,
            "NOT_RUN",
            error="Multi-user probes require an explicit local driver and disposable database.",
        )
    return recorder.summarize()
