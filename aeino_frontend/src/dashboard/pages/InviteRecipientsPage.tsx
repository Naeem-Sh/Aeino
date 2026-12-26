import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, Loader2 } from 'lucide-react'

import RecipientList from '@dashboard/components/invite/RecipientList'
import {
  useRecipientListQuery,
  useRecipientRowActions,
} from '@dashboard/hooks/useInvitation'

/**
 * Every guest on one ceremony's list.
 *
 * The invite page shows only the first few rows, because on a phone a list of
 * two hundred buries the three entry methods and the send button under a scroll
 * nobody finishes. This page is where the whole list — and the search that only
 * makes sense against a whole list — lives.
 *
 * Editing works here exactly as it does on the preview: same rows, same two
 * actions, same query key, so a change made on either page is visible on the
 * other without a refetch.
 */
export default function InviteRecipientsPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { id: idParam } = useParams<{ id: string }>()
  const ceremonyId = Number(idParam)

  const listQuery = useRecipientListQuery(ceremonyId)
  const { busyId, handleEdit, handleDelete } = useRecipientRowActions(ceremonyId)

  const data = listQuery.data

  if (listQuery.isLoading) {
    return (
      <div className="min-h-dvh pb-24 flex items-center justify-center bg-paper">
        <Loader2 size={32} className="text-primary animate-spin" />
      </div>
    )
  }

  if (listQuery.isError || !data) {
    return (
      <div className="min-h-dvh pb-24 flex flex-col bg-paper" dir="rtl">
        <main className="flex-1 flex items-center justify-center px-6">
          <div className="text-center">
            <p className="text-sm text-gray-500 mb-4">{t('errors.ceremony.not_found')}</p>
            <button
              onClick={() => navigate(`/ceremonies/${ceremonyId}/invite`)}
              className="inline-flex items-center gap-1.5 text-sm text-primary font-bold"
            >
              <ArrowRight size={15} />
              {t('invite.send.back_to_list')}
            </button>
          </div>
        </main>
      </div>
    )
  }

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 flex items-center gap-3">
        <button
          onClick={() => navigate(`/ceremonies/${ceremonyId}/invite`)}
          className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors"
          aria-label={t('buttons.back')}
        >
          <ArrowRight size={18} className="text-gray-600" />
        </button>
        <div className="flex-1 min-w-0">
          <h1 className="text-sm font-bold text-gray-900">{t('invite.list.all_title')}</h1>
          <p className="text-xs text-gray-400 truncate">{data.ceremony_title}</p>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-4 py-5 space-y-4">
        <RecipientList
          recipients={data.recipients}
          busyId={busyId}
          onEdit={handleEdit}
          onDelete={handleDelete}
        />
      </main>
    </div>
  )
}
