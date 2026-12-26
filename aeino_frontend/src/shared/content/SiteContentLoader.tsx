/**
 * SiteContentLoader — makes admin-edited public copy the source of truth, with
 * the static i18n bundle as the fallback.
 *
 * On mount it fetches the flat key→value map from GET /api/content/site and
 * merges it over the loaded `fa` / `common` i18n bundle, so every existing
 * `t('key')` call returns the DB value when present and the static locale value
 * otherwise. No per-call-site change is needed — this is the same "store is
 * source of truth, i18n is the fallback" contract used for landing/gift copy,
 * applied uniformly to the whole public surface.
 *
 * Why un-flatten first: i18next resolves a dotted key by nested navigation
 * BEFORE its flat (ignoreJSONStructure) fallback. A flat `{"a.b": v}` override
 * would therefore lose to an existing nested `a.b` value. Expanding to
 * `{a:{b:v}}` and deep-merging with overwrite makes the override win in both the
 * nested and flat source-key cases.
 */

import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'

import i18n from '@shared/i18n'
import { publicApi } from '@api/client'

interface SiteContentOut {
  values: Record<string, string>
}

type NestedContent = { [key: string]: string | NestedContent }

/**
 * Namespaces the locale files author FLAT — `errors: { 'gift.honoree.name_required': … }`
 * — while every other namespace is nested.
 *
 * Unflattening a key inside one of these creates a nested object (`errors.gift`)
 * that shadows every flat sibling under the same prefix: i18next descends into
 * the object, finds nothing, and renders the raw key to the user. Two
 * `errors.gift.*` rows in Content Studio were enough to break all 16 flat
 * `errors.gift.*` messages, so a guest who left the phone field empty on the
 * gift form was shown «errors.gift.honoree.phone_required».
 *
 * Keys in these namespaces therefore keep the authored shape: one level, with
 * the rest of the key left flat.
 */
const FLAT_NAMESPACES = new Set(['errors'])

function unflatten(flat: Record<string, string>): NestedContent {
  const root: NestedContent = {}
  for (const [key, value] of Object.entries(flat)) {
    const [head, ...rest] = key.split('.')
    if (head !== undefined && rest.length > 0 && FLAT_NAMESPACES.has(head)) {
      const existing = root[head]
      const bucket: NestedContent =
        typeof existing === 'object' && existing !== null ? (existing as NestedContent) : {}
      bucket[rest.join('.')] = value
      root[head] = bucket
      continue
    }
    const parts = key.split('.')
    const lastKey = parts[parts.length - 1]
    if (lastKey === undefined) continue
    let node = root
    for (let i = 0; i < parts.length - 1; i++) {
      const seg = parts[i]
      if (seg === undefined) continue
      const next = node[seg]
      if (typeof next !== 'object' || next === null) {
        node[seg] = {}
      }
      node = node[seg] as NestedContent
    }
    node[lastKey] = value
  }
  return root
}

export default function SiteContentLoader() {
  const { data } = useQuery({
    queryKey: ['content', 'site'],
    queryFn: () => publicApi.get<SiteContentOut>('/content/site').then(r => r.data),
    staleTime: 5 * 60_000,
    gcTime: 30 * 60_000,
    retry: 1,
  })

  useEffect(() => {
    if (!data?.values) return
    // deepMerge (3rd arg) + overwrite (4th arg) — DB values win over static copy.
    i18n.addResourceBundle('fa', 'common', unflatten(data.values), true, true)
    // addResourceBundle does not notify consumers; re-emit the current language
    // so every useTranslation() subscriber re-renders with the merged values.
    void i18n.changeLanguage(i18n.language)
  }, [data])

  return null
}
