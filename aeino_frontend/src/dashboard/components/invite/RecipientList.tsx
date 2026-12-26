import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Search, Users } from 'lucide-react'

import EmptyState from '@shared/ui/EmptyState'
import type { Recipient } from '@shared/types/invitation'
import { formatNumber } from '@shared/utils/format'
import RecipientTable from '@dashboard/components/invite/RecipientTable'

interface Props {
  recipients: Recipient[]
  /** Null while no row is being saved; otherwise the id in flight. */
  busyId: number | null
  onEdit: (id: number, values: { full_name: string; phone: string }) => Promise<boolean>
  onDelete: (id: number) => void
}

/**
 * The whole guest list, with search — what the "view all" page renders.
 *
 * The invite page itself renders `RecipientTable` directly on a short slice, so
 * search lives here rather than there: filtering a five-row preview only ever
 * hides rows the host can already see.
 *
 * Search is client-side because the whole list is already in the browser; the
 * per-ceremony cap is what makes that safe.
 */
export default function RecipientList({ recipients, busyId, onEdit, onDelete }: Props) {
  const { t } = useTranslation()
  const [search, setSearch] = useState('')

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return recipients
    // Match the digits of the phone too, so a host can paste a number to find
    // whether they already added someone.
    const digits = q.replace(/\D/g, '')
    return recipients.filter(
      (r) =>
        r.full_name.toLowerCase().includes(q) ||
        (digits !== '' && r.phone.includes(digits)),
    )
  }, [recipients, search])

  if (recipients.length === 0) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100">
        <EmptyState
          Icon={Users}
          title={t('invite.list.empty_title')}
          description={t('invite.list.empty_desc')}
        />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <div className="relative">
        <Search
          size={14}
          className="absolute top-1/2 -translate-y-1/2 right-3 text-gray-400 pointer-events-none"
        />
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t('invite.list.search_placeholder')}
          aria-label={t('invite.list.search_placeholder')}
          className="w-full bg-white border border-gray-200 rounded-xl pr-9 pl-4 py-2.5 text-sm text-gray-700 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
        />
      </div>

      {filtered.length === 0 ? (
        <div className="bg-white rounded-2xl border border-gray-100 px-6 py-12 text-center">
          <p className="text-sm text-gray-500">{t('invite.list.no_match')}</p>
        </div>
      ) : (
        <RecipientTable
          recipients={filtered}
          busyId={busyId}
          onEdit={onEdit}
          onDelete={onDelete}
        />
      )}

      <p className="text-xs text-gray-400 text-center">
        {t('invite.list.count_summary', { recipientCount: formatNumber(filtered.length) })}
      </p>
    </div>
  )
}
