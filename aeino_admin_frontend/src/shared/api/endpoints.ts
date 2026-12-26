// Endpoint URL builders — keeps URLs out of components.

const endpoints = {
  auth: {
    loginStep1: "/api/admin/auth/login",
    loginStep2: "/api/admin/auth/login/totp",
    logout: "/api/admin/auth/logout",
    me: "/api/admin/auth/me",
    changePassword: "/api/admin/auth/change-password",
    totpEnroll: "/api/admin/auth/totp/enroll",
    totpConfirm: "/api/admin/auth/totp/confirm",
    loginTotpEnrollStart: "/api/admin/auth/login/totp-enroll/start",
    loginTotpEnrollFinish: "/api/admin/auth/login/totp-enroll/finish",
    activate: "/api/admin/auth/activate",
  },
  users: {
    list: "/api/admin/users/list",
    detail: "/api/admin/users/detail",
    invite: "/api/admin/users/invite",
    update: "/api/admin/users/update",
    resetTotp: "/api/admin/users/reset-totp",
    resetPassword: "/api/admin/users/reset-password",
  },
  rbac: {
    entities: "/api/admin/rbac/entities",
    groups: "/api/admin/rbac/groups",
    permissions: "/api/admin/rbac/permissions",
    permissionsBulk: "/api/admin/rbac/permissions/bulk",
    members: "/api/admin/rbac/members",
    membersBulk: "/api/admin/rbac/members/bulk",
  },
  audit: {
    logs: "/api/admin/audit/logs",
    export: "/api/admin/audit/export",
    loginEvents: "/api/admin/audit/login-events",
    stats: "/api/admin/audit/stats",
  },
  formulas: {
    templates: "/api/admin/formulas/templates",
    versions: "/api/admin/formulas/versions",
    activate: "/api/admin/formulas/versions/activate",
    preview: "/api/admin/formulas/preview",
    contexts: "/api/admin/formulas/contexts",
  },
  accounting: {
    accounts: "/api/admin/accounting/accounts",
    accountsTree: "/api/admin/accounting/accounts/tree",
    entries: "/api/admin/accounting/journal-entries",
    entryDetail: "/api/admin/accounting/journal-entries/detail",
    confirmEntry: "/api/admin/accounting/journal-entries/confirm",
    postEntry: "/api/admin/accounting/journal-entries/post",
    reverseEntry: "/api/admin/accounting/journal-entries/reverse",
    trialBalance: "/api/admin/accounting/trial-balance",
    accountLedger: "/api/admin/accounting/account-ledger",
    balanceSheet: "/api/admin/accounting/balance-sheet",
    incomeStatement: "/api/admin/accounting/income-statement",
    fiscalPeriods: "/api/admin/accounting/fiscal-periods",
    fiscalPeriodClose: "/api/admin/accounting/fiscal-periods/close",
    fiscalPeriodReopen: "/api/admin/accounting/fiscal-periods/reopen",
  },
  settings: {
    list: "/api/admin/settings/list",
    update: "/api/admin/settings/update",
  },
  pricing: {
    base: "/api/admin/pricing",
    preview: "/api/admin/pricing/preview",
  },
  invitationPricing: {
    base: "/api/admin/invitation-pricing",
  },
  content: {
    list: "/api/admin/content/list",
    update: "/api/admin/content/update",
  },
  messageTemplates: {
    list: "/api/admin/message-templates/list",
    base: "/api/admin/message-templates/",
    preview: "/api/admin/message-templates/preview",
    placeholders: "/api/admin/message-templates/placeholders",
    ceremonyTypes: "/api/admin/message-templates/ceremony-types",
  },
  settlementMgmt: {
    list: "/api/admin/settlement-mgmt/list",
    detail: "/api/admin/settlement-mgmt/detail",
    trigger: "/api/admin/settlement-mgmt/trigger",
    markPaid: "/api/admin/settlement-mgmt/mark-paid",
    markFailed: "/api/admin/settlement-mgmt/mark-failed",
  },
  refund: {
    list: "/api/admin/refund/list",
    detail: "/api/admin/refund/detail",
    initiate: "/api/admin/refund/initiate",
    approve: "/api/admin/refund/approve",
    reject: "/api/admin/refund/reject",
  },
  hostUsers: {
    search: "/api/admin/host-users/search",
    detail: "/api/admin/host-users/detail",
    suspend: "/api/admin/host-users/suspend",
    unsuspend: "/api/admin/host-users/unsuspend",
  },
  finance: {
    revenueSummary: "/api/admin/finance/revenue-summary",
    revenueBreakdown: "/api/admin/finance/revenue-breakdown",
    ceremonyRevenue: "/api/admin/finance/ceremony-revenue",
    reconcile: "/api/admin/finance/reconcile",
  },
  ops: {
    gatewayStatus: "/api/admin/ops/gateway-status",
  },
  risk: {
    suspiciousProfiles: "/api/admin/risk/suspicious-profiles",
    reviewSuspiciousProfile: "/api/admin/risk/suspicious-profiles/review",
  },
  security: {
    blockedIps: "/api/admin/security/blocked-ips",
    blockIp: "/api/admin/security/block-ip",
    unblockIp: "/api/admin/security/unblock-ip",
  },
  support: {
    userJourney: "/api/admin/support/user-journey",
  },
  verifications: {
    pendingBankCards: "/api/admin/verifications/pending_bank_cards",
    userBankCards: "/api/admin/verifications/user_bank_cards",
    approveShebaOwner: "/api/admin/verifications/bank_card_sheba_owner",
  },
  legal: {
    judicialReport: "/api/admin/legal/judicial-report",
  },
  agreement: {
    list: "/api/admin/agreement/list",
    get: "/api/admin/agreement/get",
    source: "/api/admin/agreement/source",
    upload: "/api/admin/agreement/upload",
    compose: "/api/admin/agreement/compose",
    publish: "/api/admin/agreement/publish",
    archive: "/api/admin/agreement/archive",
    draft: "/api/admin/agreement/draft",
    downloadOriginal: "/api/admin/agreement/download-original",
    placeholders: "/api/admin/agreement/placeholders",
  },
  theme: {
    preview: "/api/admin/theme/preview",
    patch: "/api/admin/theme",
    palettes: "/api/admin/theme/palettes",
    patchPalette: "/api/admin/theme/palette",
  },
  hostCeremonies: {
    list: "/api/admin/host-ceremonies/list",
    detail: "/api/admin/host-ceremonies/detail",
    // Content Studio preview targets — published ceremonies with a short code.
    previewSamples: "/api/admin/host-ceremonies/preview-samples",
    // Guest-filed problem reports + the suspensions they can lead to. Both are
    // reached from a row in the ceremony table, so they live on its router.
    reports: "/api/admin/host-ceremonies/reports",
    openReportCount: "/api/admin/host-ceremonies/reports/open-count",
    reviewReport: "/api/admin/host-ceremonies/reports/review",
    suspension: "/api/admin/host-ceremonies/suspension",
    suspend: "/api/admin/host-ceremonies/suspend",
    liftSuspension: "/api/admin/host-ceremonies/suspension/lift",
  },
};

export default endpoints;
