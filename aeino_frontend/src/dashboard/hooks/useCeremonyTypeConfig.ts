import { useQuery } from '@tanstack/react-query'

import { publicApi } from '@api/client'
import type { CeremonyTypeConfig } from '@shared/types/ceremony'

/**
 * Roles + rule config for a ceremony type (ADR 0025). Drives the wizard's
 * dynamic principal-character inputs and date/duplicate rules.
 *
 * Shared between Step 2 (renders the beneficiary inputs) and Step 3 (renders
 * the persona review summary). React Query dedupes by key, so the two callers
 * hit the same cached response — a single network request per type.
 */
export function useCeremonyTypeConfig(code: string | null) {
  return useQuery<CeremonyTypeConfig>({
    queryKey: ['ceremony', 'type-config', code],
    queryFn: () =>
      publicApi
        .get<CeremonyTypeConfig>(
          `/ceremonies/type-config?code=${encodeURIComponent(code as string)}`,
        )
        .then((r) => r.data),
    enabled: Boolean(code),
    staleTime: 5 * 60_000,
  })
}
