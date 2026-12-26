// Legal module — shared between public (Privacy Policy) and dashboard (Terms) surfaces.
// Mirrors backend Pydantic schemas in operations/legal/schema.py + ceremony/schema.py.

/** GET /api/legal/privacy_policy — same shape as ceremony's LegalTermsOut. */
export interface PrivacyPolicyOut {
  document_id: number
  version: string
  title: string | null
  content_html: string
  content_hash: string
}
