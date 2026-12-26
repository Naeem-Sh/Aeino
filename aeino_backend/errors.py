"""Application error codes + helper.

Use `app_error(status_code, ErrorCode.X, ...)` instead of raw `HTTPException`.
i18n of error messages is the frontend's responsibility — backend only sends codes.
"""

from enum import StrEnum

from fastapi import HTTPException


class ErrorCode(StrEnum):
    """Stable, string-valued codes used by the frontend i18n layer.

    Codes are added per module as it is designed. Never reuse a code for a
    different meaning — only deprecate.
    """

    # Auth
    OTP_INVALID = "auth.otp.invalid"
    OTP_EXPIRED = "auth.otp.expired"
    OTP_TOO_MANY_ATTEMPTS = "auth.otp.too_many_attempts"
    OTP_RATE_LIMITED = "auth.otp.rate_limited"
    SESSION_EXPIRED = "auth.session.expired"
    UNAUTHORIZED = "auth.unauthorized"
    FORBIDDEN = "auth.forbidden"
    CSRF_INVALID = "auth.csrf.invalid"
    ACCOUNT_SUSPENDED = "auth.account_suspended"
    # Admin rows still live in `users` pending ADR 0039 (separate admin_users
    # table) — until that lands, a staff phone must never authenticate through
    # the public OTP flow (see operations/auth/service.py::_assert_not_admin_phone).
    OTP_ADMIN_PHONE_BLOCKED = "auth.otp.admin_phone_blocked"
    # Step-up OTP — a fresh re-authentication gate before a sensitive action
    # (identity verification, bank card registration). Distinct from the
    # login OTP: this proves the CURRENT session holder still controls the
    # phone, immediately before the sensitive write.
    STEP_UP_OTP_REQUIRED = "auth.stepup.otp_required"
    STEP_UP_OTP_INVALID = "auth.stepup.otp_invalid"
    STEP_UP_OTP_EXPIRED = "auth.stepup.otp_expired"

    # Generic
    NOT_FOUND = "error.not_found"
    VALIDATION = "error.validation"
    INTERNAL = "error.internal"
    DB_INTEGRITY_ERROR = "error.db_integrity"  # unique / FK / check constraint violation
    DB_ERROR = "error.db"  # timeout, deadlock, other SQLAlchemy errors
    RATE_LIMITED = "error.rate_limited"
    DUPLICATE_REQUEST = "error.duplicate_request"
    INVALID_INPUT = "error.invalid_input"
    ENDPOINT_DEPRECATED = "endpoint.deprecated"

    # Domain errors
    CEREMONY_NOT_FOUND = "ceremony.not_found"
    CEREMONY_SLUG_TAKEN = "ceremony.slug_taken"
    CEREMONY_TYPE_NOT_FOUND = "ceremony.type_not_found"
    GIFT_NOT_FOUND = "gift.not_found"
    USER_NOT_FOUND = "user.not_found"
    USER_IBAN_REQUIRED = "user.iban_required"
    # Name is frozen once the host has registered a bank card, to keep the
    # name↔bank identity binding stable (server-enforced on every name path).
    PROFILE_NAME_LOCKED = "profile.name_locked_after_bank"

    # Ceremony Registration v2 (ADR 0020)
    NATIONAL_ID_INVALID = "national_id.invalid"
    NATIONAL_ID_ALREADY_USED = "national_id.already_used"
    HOST_AGE_TOO_LOW = "host.age_too_low"
    HOST_IDENTITY_NOT_VERIFIED = "host.identity_not_verified"
    CEREMONY_TYPE_INACTIVE = "ceremony.type_inactive"
    # Post-publish edit carried ceremony_type_id (ADR 0027, MI-2). Raised as
    # the error type of a 422 schema rejection, not through app_error.
    CEREMONY_TYPE_LOCKED = "ceremony.type_locked"
    # Per-type rule violations (ADR 0025 — data-driven, not type-specific).
    # The duplicate cap and date window are read from the CeremonyType config.
    CEREMONY_DUPLICATE_LIMIT_REACHED = "ceremony.duplicate_limit_reached"
    CEREMONY_BENEFICIARY_NID_DUPLICATE = "ceremony.beneficiary_nid_duplicate"
    CEREMONY_DATE_OUT_OF_WINDOW = "ceremony.date_out_of_window"
    CEREMONY_DATE_MUST_BE_FUTURE = "ceremony.date_must_be_future"
    CEREMONY_DEATH_INQUIRY_NOT_VERIFIED = "ceremony.death_inquiry_not_verified"
    CEREMONY_NOT_PENDING_PAYMENT = "ceremony.not_pending_payment"
    # The row IS pending_payment, but step 3 (legal acceptance) never ran, so
    # there is no accepted contract to charge against. Distinct from
    # NOT_PENDING_PAYMENT because the remedy is the opposite: not «this ceremony
    # is past paying for» but «finish the registration you started».
    CEREMONY_SETUP_NOT_STARTED = "ceremony.setup_not_started"
    CEREMONY_CANCEL_REQUIRES_PENDING = "ceremony.cancel_requires_pending"
    CEREMONY_ALREADY_PUBLISHED = "ceremony.already_published"
    CEREMONY_EXPIRED = "ceremony.expired"
    CEREMONY_PROVINCE_INVALID = "ceremony.province_invalid"
    CEREMONY_CITY_INVALID = "ceremony.city_invalid"
    BANK_CARD_INVALID_CARD = "bank_card.invalid_card"
    BANK_CARD_INVALID_SHEBA = "bank_card.invalid_sheba"
    BANK_CARD_HOLDER_MISMATCH = "bank_card.holder_mismatch"
    BANK_CARD_OWNER_NOT_VERIFIED = "bank_card.owner_not_verified"
    BANK_CARD_NOT_FOUND = "bank_card.not_found"
    BANK_CARD_IN_USE = "bank_card.in_use"
    BANK_CARD_REQUIRED = "bank_card.required"  # no default card set when required
    # Withdrawal blocked: card pending admin/central-bank owner verification.
    BANK_CARD_NOT_APPROVED = "bank_card.not_approved"
    LEGAL_TERMS_NOT_ACCEPTED = "legal.terms_not_accepted"

    # Agreement documents (ADR 0026) — versioned hosting agreement
    AGREEMENT_NOT_FOUND = "agreement.not_found"  # no published version for the key
    AGREEMENT_INVALID_FILE = "agreement.invalid_file"  # bad ext / mime / magic-bytes / .docm
    AGREEMENT_FILE_TOO_LARGE = "agreement.file_too_large"  # exceeds legal.max_upload_bytes
    AGREEMENT_INVALID_STATE = (
        "agreement.invalid_state"  # transition not allowed from current status
    )
    # A parameter the contract names is missing or malformed on the ceremony —
    # raised before the setup-fee payment so the host can go back and fix it.
    # Carries `problems`: [{placeholder, label, code}].
    CONTRACT_PARAMETERS_INVALID = "contract.parameters_invalid"
    # The composed/uploaded body contains placeholder-shaped text that will
    # never substitute (e.g. `{{تاریخ روز}}` instead of `{signed_at_date}`) —
    # refused before the draft is ever created, not just flagged after.
    # Carries `mistakes`: [str] (the raw offending fragments, verbatim).
    AGREEMENT_PLACEHOLDER_MISTAKE = "agreement.placeholder_mistake"

    # Admin auth
    ADMIN_INVALID_CREDENTIALS = "admin.auth.invalid_credentials"
    ADMIN_TOTP_REQUIRED = "admin.auth.totp_required"
    ADMIN_TOTP_INVALID = "admin.auth.totp_invalid"
    ADMIN_LOCKED = "admin.auth.locked"
    ADMIN_FORCE_PASSWORD_CHANGE = "admin.auth.force_password_change"  # noqa: S105
    ADMIN_FORCE_TOTP_ENROLL = "admin.auth.force_totp_enroll"
    ADMIN_IP_BINDING_MISMATCH = "admin.auth.ip_binding_mismatch"
    ADMIN_EMAIL_TAKEN = "admin.user.email_taken"
    ADMIN_USER_NOT_FOUND = "admin.user.not_found"
    ADMIN_CANT_REMOVE_SELF = "admin.user.cant_remove_self"
    ADMIN_CANT_REMOVE_LAST_SUPER = "admin.user.cant_remove_last_super"

    # Access control (RBAC)
    ACCESS_ENTITY_NOT_FOUND = "access.entity.not_found"
    ACCESS_ENTITY_KEY_TAKEN = "access.entity.key_taken"
    ACCESS_GROUP_NOT_FOUND = "access.group.not_found"
    ACCESS_GROUP_NAME_TAKEN = "access.group.name_taken"
    ACCESS_MEMBERSHIP_NOT_FOUND = "access.membership.not_found"
    ACCESS_PERMISSION_DENIED = "access.permission.denied"

    # Formula engine
    FORMULA_NOT_FOUND = "formula.not_found"
    FORMULA_CODE_TAKEN = "formula.code_taken"
    FORMULA_VERSION_NOT_FOUND = "formula.version.not_found"
    FORMULA_SYNTAX_ERROR = "formula.syntax_error"
    FORMULA_UNKNOWN_VARIABLE = "formula.unknown_variable"
    FORMULA_UNKNOWN_FUNCTION = "formula.unknown_function"
    FORMULA_FORBIDDEN_NODE = "formula.forbidden_node"
    FORMULA_EVAL_ERROR = "formula.eval_error"

    # Accounting
    ACC_ACCOUNT_NOT_FOUND = "acc.account.not_found"
    ACC_ACCOUNT_CODE_TAKEN = "acc.account.code_taken"
    ACC_JOURNAL_NOT_FOUND = "acc.journal.not_found"
    ACC_JOURNAL_NOT_BALANCED = "acc.journal.not_balanced"
    ACC_JOURNAL_LOCKED = "acc.journal.locked"
    ACC_ACCOUNT_NOT_DETAIL = "acc.account.not_detail"
    ACC_JOURNAL_NUMBER_CONFLICT = "acc.journal.number_conflict"
    ACC_JOURNAL_NOT_POSTED = "acc.journal.not_posted"
    ACC_JOURNAL_ALREADY_REVERSED = "acc.journal.already_reversed"
    ACC_PERIOD_NOT_FOUND = "acc.period.not_found"
    ACC_PERIOD_EXISTS = "acc.period.exists"
    ACC_PERIOD_CLOSED = "acc.period.closed"
    ACC_PERIOD_ALREADY_CLOSED = "acc.period.already_closed"
    ACC_PERIOD_NOT_CLOSED = "acc.period.not_closed"

    # System settings
    SETTING_NOT_FOUND = "setting.not_found"
    SETTING_LOCKED = "setting.locked"

    # KYC
    KYC_ALREADY_VERIFIED = "kyc.already_verified"
    KYC_NOT_VERIFIED = "kyc.not_verified"
    KYC_NATIONAL_ID_REQUIRED = "kyc.national_id_required"
    KYC_BIRTH_DATE_REQUIRED = "kyc.birth_date_required"
    KYC_PROVIDER_NOT_CONFIGURED = "kyc.provider_not_configured"
    KYC_PROVIDER_ERROR = "kyc.provider_error"
    KYC_WEBHOOK_INVALID_SIGNATURE = "kyc.webhook_invalid_signature"
    KYC_REQUEST_NOT_FOUND = "kyc.request_not_found"

    # Payment
    PAYMENT_TRANSACTION_NOT_FOUND = "payment.transaction.not_found"
    PAYMENT_INVALID_SIGNATURE = "payment.invalid_signature"
    PAYMENT_INVALID_AUTHORITY = "payment.invalid_authority"
    PAYMENT_AMOUNT_MISMATCH = "payment.amount_mismatch"
    PAYMENT_GATEWAY_ERROR = "payment.gateway_error"
    PAYMENT_VERIFY_FAILED = "payment.verify_failed"
    PAYMENT_GATEWAY_NOT_CONFIGURED = "payment.gateway_not_configured"

    # Gift
    GIFT_AMOUNT_BELOW_MIN = "gift.amount.below_min"
    GIFT_AMOUNT_ABOVE_MAX = "gift.amount.above_max"
    GIFT_CEREMONY_NOT_PUBLISHED = "gift.ceremony.not_published"
    GIFT_CEREMONY_CLOSED = "gift.ceremony.closed"
    # Distinct from CLOSED on purpose: «the host ended this» and «the deadline
    # passed» are different facts to a guest holding a payment page, and only
    # the second one has a time they could have acted before (ADR 0028).
    GIFT_CEREMONY_WINDOW_EXPIRED = "gift.ceremony.window_expired"
    # A host trying to export the gift list before the ceremony's gift window
    # has ended (ADR 0028) — the totals would still be provisional.
    GIFT_LIST_EXPORT_WINDOW_OPEN = "gift.list.export_window_open"
    GIFT_HOST_SUSPENDED = "gift.host_suspended"
    GIFT_HONOREE_NAME_REQUIRED = "gift.honoree.name_required"
    GIFT_HONOREE_PHONE_REQUIRED = "gift.honoree.phone_required"
    GIFT_HONOREE_DUPLICATE = "gift.honoree.duplicate"
    GIFT_HONOREE_SELF_DUPLICATE = "gift.honoree.self_duplicate"
    # Soft guard (409): the payer already has a PAID gift in their own name on
    # this ceremony. Not an error — a second one is allowed — but confirmed once
    # via `confirm_duplicate` so a double-tap or a forgotten earlier payment is
    # caught before a second charge. Distinct from SELF_DUPLICATE, which is a
    # hard 400 for the same person appearing twice within ONE payment.
    GIFT_DUPLICATE_SELF_NEEDS_CONFIRM = "gift.duplicate_self_needs_confirm"
    GIFT_ALREADY_PAID = "gift.already_paid"
    GIFT_FORBIDDEN = "gift.forbidden"

    # Notification
    NOTIFICATION_TEMPLATE_NOT_FOUND = "notification.template.not_found"
    NOTIFICATION_DISPATCH_FAILED = "notification.dispatch.failed"
    NOTIFICATION_INVALID_TRIGGER = "notification.invalid_trigger"
    # Also raised for a message that exists but belongs to someone else — the
    # inbox answers both cases identically so it cannot be walked for ids.
    NOTIFICATION_MESSAGE_NOT_FOUND = "notification.message.not_found"

    # Settlement
    SETTLEMENT_NOT_FOUND = "settlement.not_found"
    SETTLEMENT_FORBIDDEN = "settlement.forbidden"
    SETTLEMENT_IBAN_REQUIRED = "settlement.iban_required"
    SETTLEMENT_PENDING_EXISTS = "settlement.pending_exists"
    SETTLEMENT_NO_PAID_GIFTS = "settlement.no_paid_gifts"
    SETTLEMENT_BALANCE_BELOW_MIN = "settlement.balance_below_min"
    SETTLEMENT_INVALID_STATE = "settlement.invalid_state"
    SETTLEMENT_GIFT_OVERLAP = "settlement.gift_overlap"  # gift claimed by >1 active settlement
    # settlement carries a host-recorded cash gift — money that never reached Aeino
    SETTLEMENT_NON_GATEWAY_GIFT = "settlement.non_gateway_gift"

    # Profile completeness
    PROFILE_INCOMPLETE = "user.profile_incomplete"

    # Host user management
    HOST_USER_ALREADY_SUSPENDED = "host_user.already_suspended"
    HOST_USER_NOT_SUSPENDED = "host_user.not_suspended"

    # Admin refund management
    REFUND_NOT_FOUND = "refund.not_found"
    REFUND_GIFT_NOT_PAID = "refund.gift_not_paid"
    REFUND_ALREADY_EXISTS = "refund.already_exists"
    REFUND_INVALID_STATE = "refund.invalid_state"
    REFUND_GIFT_ALREADY_SETTLED = "refund.gift_already_settled"  # money already paid out to host
    REFUND_CASH_GIFT = "refund.cash_gift"  # host-recorded cash gift — no gateway money to return
    REFUND_SELF_APPROVAL_FORBIDDEN = "refund.self_approval_forbidden"  # maker-checker (four-eyes)

    # Gift-history consent (ADR 0021)
    CONSENT_TRANSITION_FORBIDDEN = "consent.transition.forbidden"
    CONSENT_ALREADY_DECIDED = "consent.already_decided"
    CONSENT_PHRASE_MISMATCH = "consent.phrase.mismatch"

    # Security — IP blocklist
    IP_BLOCKED = "security.ip.blocked"
    IP_BLOCKLIST_ALREADY_BLOCKED = "security.ip.already_blocked"
    IP_BLOCKLIST_NOT_FOUND = "security.ip.not_found"

    # Risk — suspicious profile (repeated payments by one profile in one ceremony)
    SUSPICIOUS_PROFILE_FLAG_NOT_FOUND = "risk.suspicious_profile.not_found"
    SUSPICIOUS_PROFILE_ALREADY_REVIEWED = "risk.suspicious_profile.already_reviewed"

    # Theme — ceremony-type palettes
    # A palette whose foreground/background pair falls below WCAG AA. Its own
    # code rather than a generic VALIDATION because the admin editor names the
    # two offending fields and quotes the measured ratio; a generic code would
    # leave the operator with a colour picker and no idea which swatch to move.
    THEME_CONTRAST_TOO_LOW = "theme.contrast_too_low"
    THEME_PALETTE_MODE_UNKNOWN = "theme.palette.mode_unknown"

    # Invitations — the host's guest list
    INVITATION_RECIPIENT_NOT_FOUND = "invitation.recipient.not_found"
    INVITATION_RECIPIENT_DUPLICATE = "invitation.recipient.duplicate"
    INVITATION_RECIPIENT_LOCKED = "invitation.recipient.locked"
    INVITATION_INVALID_PHONE = "invitation.invalid_phone"
    INVITATION_INVALID_NAME = "invitation.invalid_name"
    # The ceremony exists and is the caller's, but is not in a state where a
    # guest list can still be edited (unpaid draft, closed, expired, archived).
    INVITATION_CEREMONY_NOT_ELIGIBLE = "invitation.ceremony_not_eligible"
    INVITATION_BATCH_TOO_LARGE = "invitation.batch_too_large"
    # The whole invitation feature is gated on a verified setup-fee payment
    # (ADR 0035 §8) — a ceremony that never paid has no guest list at all.
    INVITATION_SETUP_FEE_UNPAID = "invitation.setup_fee_unpaid"
    # Dispatch (phase 2)
    INVITATION_ORDER_NOT_FOUND = "invitation.order.not_found"
    INVITATION_ORDER_IN_PROGRESS = "invitation.order.in_progress"
    INVITATION_NO_RECIPIENTS = "invitation.no_recipients"
    INVITATION_PACKAGE_UNKNOWN = "invitation.package.unknown"
    INVITATION_PACKAGE_QTY_INVALID = "invitation.package.qty_invalid"
    INVITATION_ATTEMPTS_INVALID = "invitation.attempts_invalid"
    INVITATION_NOTHING_TO_BUY = "invitation.nothing_to_buy"
    INVITATION_TEMPLATE_MISSING = "invitation.template_missing"
    INVITATION_MESSAGE_TOO_LONG = "invitation.message_too_long"
    INVITATION_MESSAGE_NOT_ACCEPTED = "invitation.message_not_accepted"

    # Support tickets
    SUPPORT_TICKET_NOT_FOUND = "support.ticket.not_found"
    SUPPORT_TICKET_CLOSED = "support.ticket.closed"
    SUPPORT_GUEST_IDENTITY_REQUIRED = "support.guest.identity_required"

    # Ceremony reports — a guest reporting a ceremony as problematic
    CEREMONY_REPORT_NOT_FOUND = "ceremony_report.not_found"
    # The short code the reporter typed matches no published ceremony. Distinct
    # from CEREMONY_NOT_FOUND so the report form can say «کد مراسم اشتباه است»
    # without implying the guest's own gift page vanished.
    CEREMONY_REPORT_CODE_NOT_FOUND = "ceremony_report.code_not_found"
    CEREMONY_REPORT_RATE_LIMITED = "ceremony_report.rate_limited"
    CEREMONY_REPORT_DUPLICATE = "ceremony_report.duplicate"
    CEREMONY_REPORT_ALREADY_REVIEWED = "ceremony_report.already_reviewed"

    # Identity suspension — an admin-applied block on a national id or a phone,
    # keyed on the identifier rather than on a User row, so it survives the
    # account being deleted or the person re-registering with a new number.
    IDENTITY_NATIONAL_ID_SUSPENDED = "identity.national_id_suspended"
    IDENTITY_BENEFICIARY_SUSPENDED = "identity.beneficiary_suspended"
    IDENTITY_SUSPENSION_NOTHING_SELECTED = "identity.suspension.nothing_selected"
    IDENTITY_SUSPENSION_NOT_FOUND = "identity.suspension.not_found"


def app_error(status_code: int, code: ErrorCode, **details: object) -> HTTPException:
    """Construct an HTTPException with a structured error payload."""
    payload: dict[str, object] = {"code": code.value}
    if details:
        payload["details"] = details
    return HTTPException(status_code=status_code, detail=payload)
