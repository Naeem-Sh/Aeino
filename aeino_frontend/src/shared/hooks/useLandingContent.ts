import { useQuery } from '@tanstack/react-query'

import { publicApi } from '@api/client'
import type { LandingContent } from '@shared/types/content'
import { LANDING_CONTENT_FALLBACK } from '@shared/constants/landingContentFallback'

/**
 * Homepage hero copy (tagline + description), admin-editable via
 * `/api/content/landing`. Shared by the landing page itself and every
 * printable document that reprints the brand header (gift receipt, gift
 * list) so the same wording appears under the logo everywhere it shows up.
 */
export function useLandingContent(): LandingContent {
  const { data } = useQuery<LandingContent>({
    queryKey: ['content', 'landing'],
    queryFn: () => publicApi.get<LandingContent>('/content/landing').then(r => r.data),
    staleTime: 10 * 60_000,
  })
  return { ...LANDING_CONTENT_FALLBACK, ...data }
}
