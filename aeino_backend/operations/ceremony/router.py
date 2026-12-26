"""FastAPI router for the ceremony module.

Per ADR 0020 the ceremony creation flow is a three-step wizard:

  POST /api/ceremonies/wizard/step1           — host identity verification
  POST /api/ceremonies/wizard/step2           — ceremony information draft
  POST /api/ceremonies/wizard/step3?id=...    — setup-fee payment initiate
  GET  /api/ceremonies/wizard/draft?id=...    — read back an unfinished draft
  POST /api/ceremonies/retry_payment?id=...   — re-initiate failed setup payment
  POST /api/ceremonies/cancel?id=...          — abandon an unpaid registration
  GET  /api/ceremonies/setup_payment_return   — public, gateway redirect target

The legacy single-form ``POST /api/ceremonies`` is gone — replaced with a 410
that points the client at the wizard. PATCH /detail stays for post-publish
edits (cover image, title, venue).
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db_session
from errors import ErrorCode, app_error
from net_utils import frontend_base, resolve_return_origin
from operations.admin.audit.writer import record_admin_action
from operations.auth.dependencies import get_current_user, require_csrf
from operations.auth.schema import MeOut
from operations.payment.client import PaymentClient
from settings import settings

from .rate_limit import enforce_public_ceremony_limit, record_failure
from .registration_v2 import (
    svc_get_ceremony_draft,
    svc_publish_after_verify,
    svc_retry_setup_payment,
    svc_step1_verify_host_identity,
    svc_step2_save_ceremony_draft,
    svc_step3_initiate_setup_payment,
)
from .schema import (
    AgreementAcceptedOut,
    CeremonyDraftResumeOut,
    CeremonyDraftStep2In,
    CeremonyDraftStep2Out,
    CeremonyListPageOut,
    CeremonyOut,
    CeremonyPublicOut,
    CeremonySetupPaymentRetryOut,
    CeremonyStatsOut,
    CeremonyTypeConfigOut,
    CeremonyTypeOut,
    CeremonyUpdate,
    HostIdentityStep1In,
    HostIdentityStep1Out,
    LegalTermsOut,
    SetupPaymentStep3In,
    SetupPaymentStep3Out,
)
from .service import (
    svc_archive_ceremony,
    svc_cancel_pending_ceremony,
    svc_close_ceremony,
    svc_get_accepted_agreement,
    svc_get_active_legal_terms,
    svc_get_ceremony,
    svc_get_ceremony_stats,
    svc_get_ceremony_type_config,
    svc_get_public_ceremony,
    svc_list_ceremonies,
    svc_list_ceremony_types,
    svc_update_ceremony,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ceremonies", tags=["ceremonies"])


def _api_base(request: Request) -> str:
    if settings.api_base:
        return settings.api_base
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    return f"{proto}://{request.url.netloc}"


def _client_ip(request: Request) -> str:
    # Trusted-proxy-aware resolver (net_utils) — never the spoofable leftmost XFF.
    from net_utils import client_ip

    return client_ip(request)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


# ─────────────── Public lookups ───────────────


@router.get(
    "/public",
    response_model=CeremonyPublicOut,
    dependencies=[Depends(enforce_public_ceremony_limit)],
)
async def get_public_ceremony(
    request: Request,
    code: str = Query(...),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyPublicOut:
    """Public — no auth (guests must view a ceremony before logging in).

    Failed lookups bump a per-IP counter (ADR 0021 § P6 — anti-enumeration).
    The ``enforce_public_ceremony_limit`` dependency rejects with 429 once
    an IP exceeds the budget, before any DB work is done.
    """
    try:
        return await svc_get_public_ceremony(db, code)
    except HTTPException as exc:
        if exc.status_code == 404:
            await record_failure(request)
        raise


@router.get(
    "/types",
    response_model=list[CeremonyTypeOut],
    dependencies=[Depends(get_current_user)],
)
async def list_ceremony_types(
    db: AsyncSession = Depends(get_db_session),
) -> list[CeremonyTypeOut]:
    return await svc_list_ceremony_types(db)


@router.get(
    "/type-config",
    response_model=CeremonyTypeConfigOut,
    dependencies=[Depends(get_current_user)],
)
async def get_ceremony_type_config(
    code: str = Query(...),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyTypeConfigOut:
    """Roles + rule config for an active ceremony type (ADR 0025) — the wizard
    reads this to render the dynamic principal-character inputs for the
    selected type."""
    return await svc_get_ceremony_type_config(db, code)


@router.get(
    "/legal_terms",
    response_model=LegalTermsOut,
    dependencies=[Depends(get_current_user)],
)
async def get_legal_terms(
    ceremony_id: int | None = Query(
        None,
        description=(
            "Render the contract for this ceremony — parameters resolved, plus the "
            "review list and any problems. Omit for the bare template."
        ),
    ),
    db: AsyncSession = Depends(get_db_session),
    current_user: MeOut = Depends(get_current_user),
) -> LegalTermsOut:
    """Return the hosting agreement (sanitized HTML) the host accepts in step 3.

    Serves the immutable published ``agreement_documents`` row (ADR 0026) — 404
    ``AGREEMENT_NOT_FOUND`` when none is published yet. With ``ceremony_id`` the
    body comes back with this ceremony's own parameters substituted, which is
    what step 3 asks for: a host must read the contract that names their date
    and their parties, not the template that names an example."""
    return await svc_get_active_legal_terms(db, ceremony_id, current_user.id)


# ─────────────── Host's ceremonies list ───────────────


@router.get(
    "",
    response_model=CeremonyListPageOut,
    dependencies=[Depends(get_current_user)],
)
async def list_ceremonies(
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> CeremonyListPageOut:
    return await svc_list_ceremonies(db, current_user.id, page, page_size)


# ─────────────── Legacy single-form create — GONE (ADR 0020) ───────────────


@router.post(
    "",
    response_model=None,  # always raises 410 — deprecated endpoint
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def create_ceremony_legacy_gone() -> None:
    """Legacy single-form endpoint is gone. Use the wizard endpoints.

    Returns 410 with a structured error code so the client can route the
    user to the wizard automatically.
    """
    raise app_error(
        410,
        ErrorCode.ENDPOINT_DEPRECATED,
        replacement="POST /api/ceremonies/wizard/step1 → step2 → step3",
    )


# ─────────────── Wizard step 1 — host identity ───────────────


@router.post(
    "/wizard/step1",
    response_model=HostIdentityStep1Out,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def wizard_step1_host_identity(
    body: HostIdentityStep1In,
    request: Request,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> HostIdentityStep1Out:
    result = await svc_step1_verify_host_identity(db, current_user.id, body)

    if body.identity_verified_toggle and result.host_identity_verified_at is not None:
        await record_admin_action(
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="ceremony.host_identity_verified",
            resource_type="user",
            resource_id=current_user.id,
            request_method="POST",
            request_path="/api/ceremonies/wizard/step1",
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            request_id=_request_id(request),
            metadata={
                "national_id_last4": result.national_id[-4:],
                "verified_at": result.host_identity_verified_at.isoformat(),
                "toggle_source": "wizard_step1",
            },
        )
    return result


# ─────────────── Wizard step 2 — ceremony draft ───────────────


@router.post(
    "/wizard/step2",
    response_model=CeremonyDraftStep2Out,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def wizard_step2_ceremony_draft(
    body: CeremonyDraftStep2In,
    request: Request,
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyDraftStep2Out:
    result = await svc_step2_save_ceremony_draft(db, current_user.id, body)

    # Audit the death-inquiry assertion whenever the host set the toggle. Which
    # types actually require it is decided in the service from the type config
    # (date_rule == 'past_window'); the router stays type-agnostic (ADR 0025).
    if body.death_inquiry_verified_toggle:
        primary_nid = body.beneficiary_primary.national_id
        await record_admin_action(
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            action="ceremony.death_inquiry_verified",
            resource_type="ceremony",
            resource_id=result.ceremony_id,
            request_method="POST",
            request_path="/api/ceremonies/wizard/step2",
            ip_address=_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            request_id=_request_id(request),
            metadata={
                "ceremony_type_code": body.ceremony_type_code,
                "deceased_nid_last4": primary_nid[-4:] if primary_nid else None,
                "toggle_source": "wizard_step2",
            },
        )
    return result


# ─────────────── Wizard step 3 — setup-fee payment ───────────────


@router.post(
    "/wizard/step3",
    response_model=SetupPaymentStep3Out,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def wizard_step3_initiate_setup_payment(
    body: SetupPaymentStep3In,
    request: Request,
    id: int = Query(..., gt=0, description="ceremony_id from step 2"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> SetupPaymentStep3Out:
    result = await svc_step3_initiate_setup_payment(
        db,
        user_id=current_user.id,
        ceremony_id=id,
        payload=body,
        api_base=_api_base(request),
        accepted_ip=_client_ip(request),
        accepted_user_agent=request.headers.get("user-agent"),
        return_origin=resolve_return_origin(request),
    )

    return result


# ─────────────── Resume an unfinished draft ───────────────


@router.get(
    "/wizard/draft",
    response_model=CeremonyDraftResumeOut,
    dependencies=[Depends(get_current_user)],
)
async def wizard_get_draft(
    id: int = Query(..., gt=0, description="ceremony_id of a pending_payment draft"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyDraftResumeOut:
    """Re-hydrate the wizard for a registration the host walked away from.

    The wizard's own draft lives in sessionStorage and dies with the tab, so
    without this the host's only route back to an unpaid ceremony was to start
    over — which the duplicate cap then refused.
    """
    return await svc_get_ceremony_draft(db, user_id=current_user.id, ceremony_id=id)


# ─────────────── Retry setup payment ───────────────


@router.post(
    "/retry_payment",
    response_model=CeremonySetupPaymentRetryOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def retry_setup_payment(
    request: Request,
    id: int = Query(..., gt=0, description="ceremony_id stuck in pending_payment"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonySetupPaymentRetryOut:
    return await svc_retry_setup_payment(
        db,
        user_id=current_user.id,
        ceremony_id=id,
        api_base=_api_base(request),
        return_origin=resolve_return_origin(request),
    )


# ─────────────── Public callback — setup-fee gateway return ───────────────


@router.get(
    "/setup_payment_return",
    response_class=RedirectResponse,  # gateway redirects host's browser — no JSON body
)
async def setup_payment_return(
    request: Request,
    Authority: str = Query(..., min_length=4, max_length=255),
    Status: str = Query(..., pattern=r"^(OK|NOK)$"),
    Signature: str = Query(..., min_length=8, max_length=256),
    db: AsyncSession = Depends(get_db_session),
) -> RedirectResponse:
    """Public endpoint — gateway redirects the host's browser back here after
    paying the setup fee.

    Mirrors ``svc_handle_gateway_return`` in the gift module: validate the
    callback through the payment facade, then on success flip the ceremony
    to ``published`` (slug + short_code generated here). Returns a 303 to
    the dashboard with a status query so the FE can render success/failure.
    """
    api_base = _api_base(request)
    client = PaymentClient(api_base=api_base)
    callback = await client.process_callback(
        db,
        authority=Authority,
        callback_status=Status,
        signature=Signature,
    )

    # The origin the host was browsing when they started the payment, recorded
    # on the transaction at step 3. The gateway's return request carries no
    # Origin of its own, so this is the only way to send them back where they
    # came from.
    return_origin = await client.get_return_origin(db, callback.payment_transaction_id)

    if callback.purpose != "ceremony_setup" or callback.ceremony_id is None:
        # The mock gateway will always include both fields for setup-fee
        # transactions. Anything else here means a misrouted callback.
        logger.error(
            "setup_payment_return received non-setup callback: purpose=%s, tx_id=%s",
            callback.purpose,
            callback.payment_transaction_id,
        )
        return RedirectResponse(
            url=_build_setup_failure_redirect(None, "wrong_purpose", return_origin),
            status_code=303,
        )

    ceremony_id = int(callback.ceremony_id)

    if callback.status == "verified":
        publish_result = await svc_publish_after_verify(
            db, ceremony_id, callback.payment_transaction_id
        )
        return RedirectResponse(
            url=_build_setup_success_redirect(
                ceremony_id, publish_result.get("slug"), return_origin
            ),
            status_code=303,
        )

    # callback.status == "failed"
    return RedirectResponse(
        url=_build_setup_failure_redirect(ceremony_id, callback.code, return_origin),
        status_code=303,
    )


def _build_setup_success_redirect(
    ceremony_id: int, slug: str | None, return_origin: str | None = None
) -> str:
    fe = frontend_base(return_origin)
    qslug = f"&slug={slug}" if slug else ""
    return f"{fe}/ceremonies/{ceremony_id}?setup=paid{qslug}"


def _build_setup_failure_redirect(
    ceremony_id: int | None, code: str | None, return_origin: str | None = None
) -> str:
    fe = frontend_base(return_origin)
    qcode = f"&code={code}" if code else ""
    if ceremony_id is None:
        return f"{fe}/ceremonies?setup=failed{qcode}"
    return f"{fe}/ceremonies/{ceremony_id}?setup=failed{qcode}"


# ─────────────── Ceremony stats (live totals) ───────────────


@router.get(
    "/stats",
    response_model=CeremonyStatsOut,
    dependencies=[Depends(get_current_user)],
)
async def get_ceremony_stats(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyStatsOut:
    """Live paid-gift totals for a host's ceremony. 30 s Redis cache."""
    return await svc_get_ceremony_stats(db, id, current_user.id)


# ─────────────── Ceremony detail + update (post-publish) ───────────────


@router.get(
    "/agreement-accepted",
    response_model=AgreementAcceptedOut,
    dependencies=[Depends(get_current_user)],
)
async def get_accepted_agreement(
    id: int = Query(..., gt=0, description="ceremony_id"),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> AgreementAcceptedOut:
    """Return the *frozen* agreement version the host accepted for this ceremony
    (ADR 0026) — always the snapshot accepted at registration, never the
    currently-active version. Host-scoped: only the owner can read it."""
    return await svc_get_accepted_agreement(db, id, current_user.id)


@router.get(
    "/detail",
    response_model=CeremonyOut,
    dependencies=[Depends(get_current_user)],
)
async def get_ceremony(
    id: int = Query(...),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyOut:
    return await svc_get_ceremony(db, id, current_user.id)


@router.patch(
    "/detail",
    response_model=CeremonyOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def update_ceremony(
    body: CeremonyUpdate,
    id: int = Query(...),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyOut:
    return await svc_update_ceremony(db, id, current_user.id, body)


# ─────────────── Lifecycle transitions ───────────────


@router.post(
    "/close",
    response_model=CeremonyOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def close_ceremony(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyOut:
    """Host-initiated close on a published ceremony — guests can no longer gift."""
    return await svc_close_ceremony(db, id, current_user.id)


@router.post(
    "/cancel",
    response_model=CeremonyOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def cancel_pending_ceremony(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyOut:
    """Host-initiated abandonment of a registration whose setup fee never paid.

    Moves the draft to ``expired``, which releases the beneficiary's national ID
    from the duplicate cap immediately rather than after the TTL sweep.
    """
    return await svc_cancel_pending_ceremony(db, id, current_user.id)


@router.post(
    "/archive",
    response_model=CeremonyOut,
    dependencies=[Depends(get_current_user), Depends(require_csrf)],
)
async def archive_ceremony(
    id: int = Query(..., gt=0),
    current_user: MeOut = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> CeremonyOut:
    """Host-initiated archive — removes from active lists, retains data."""
    return await svc_archive_ceremony(db, id, current_user.id)
