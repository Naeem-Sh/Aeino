// Public marketing-copy content. Mirrors backend Pydantic schema in
// operations/content/schema.py.

/** GET /api/content/landing — homepage hero/marketing copy, admin-editable. */
export interface LandingContent {
  tagline: string
  description: string
  cta_host: string
  cta_guest: string
  cta_guest_desc: string
  modes_title: string
  mode_festive_title: string
  mode_festive_desc: string
  mode_somber_title: string
  mode_somber_desc: string
  how_title: string
  step1_title: string
  step1_desc: string
  step2_title: string
  step2_desc: string
  step3_title: string
  step3_desc: string
  trust_secure: string
  trust_secure_note: string
}
