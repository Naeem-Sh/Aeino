import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, Loader2, Lock, Mail, MailOpen, Pencil, Trash2, X } from 'lucide-react'

import type { Recipient, RecipientStatus } from '@shared/types/invitation'
import { formatPhoneForDisplay } from '@shared/utils/phone'
import { formatJalaliDateTime, formatNumber } from '@shared/utils/format'
import {
  dispatchStatusMeta,
  isRecipientEditable,
} from '@dashboard/components/invite/dispatchStatus'

interface Props {
  recipients: Recipient[]
  /** Null while no row is being saved; otherwise the id in flight. */
  busyId: number | null
  onEdit: (id: number, values: { full_name: string; phone: string }) => Promise<boolean>
  onDelete: (id: number) => void
}

/**
 * The guest list, as the same plain table «همیاری‌های من» uses.
 *
 * `table-fixed` + a colgroup rather than auto layout, for the reason spelled
 * out in `MyGiftsPage`: with auto layout the columns size to their content and
 * on a 360px phone the last one falls off the edge of a table nobody thinks to
 * drag sideways. Fixed widths make the two narrow columns a decision — the
 * phone column is sized so an 11-digit number never wraps, the action column so
 * two 32px buttons always fit — and the name column absorbs the rest.
 */
export default function RecipientTable({
  recipients,
  busyId,
  onEdit,
  onDelete,
}: Props) {
  const { t } = useTranslation()
  const [editingId, setEditingId] = useState<number | null>(null)

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-x-auto">
      <table className="w-full table-fixed text-right border-collapse">
        <colgroup>
          <col className="w-8" />
          <col />
          <col className="w-[7.5rem]" />
          <col className="w-[4.5rem]" />
        </colgroup>
        <thead>
          <tr className="bg-gray-50 text-[11px] font-semibold text-gray-500">
            <th scope="col" className="px-1.5 py-2.5">
              {t('invite.list.col_row')}
            </th>
            <th scope="col" className="px-1.5 py-2.5">
              {t('invite.list.col_name')}
            </th>
            <th scope="col" className="px-1.5 py-2.5">
              {t('invite.list.col_phone')}
            </th>
            <th scope="col" className="px-1.5 py-2.5">
              <span className="sr-only">{t('invite.list.col_actions')}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {recipients.map((recipient, index) =>
            editingId === recipient.id ? (
              <EditRow
                key={recipient.id}
                recipient={recipient}
                rowNumber={index + 1}
                saving={busyId === recipient.id}
                onCancel={() => setEditingId(null)}
                onSave={async (values) => {
                  const ok = await onEdit(recipient.id, values)
                  if (ok) setEditingId(null)
                }}
              />
            ) : (
              <ReadRow
                key={recipient.id}
                recipient={recipient}
                rowNumber={index + 1}
                busy={busyId === recipient.id}
                onEdit={() => setEditingId(recipient.id)}
                onDelete={() => onDelete(recipient.id)}
              />
            ),
          )}
        </tbody>
      </table>
    </div>
  )
}

/**
 * Whether this guest's invitation actually went out, beside their name.
 *
 * Renders nothing for `pending`. Every guest starts there, so a badge on every
 * row would say only "a list exists" — and it would do it loudest on the screen
 * of a host who has not sent anything yet.
 *
 * The icon carries a label rather than leaning on its colour: the four states
 * are two greens-and-reds apart at a glance, and the project standard is that
 * colour never conveys state alone.
 */
function DispatchTick({ status }: { status: RecipientStatus }) {
  const { t } = useTranslation()
  const meta = dispatchStatusMeta(status)
  if (!meta) return null

  const label = t(`invite.send.status.${meta.key}`)
  const Icon = meta.icon
  return (
    <span title={label} aria-label={label} role="img" className="shrink-0 flex items-center">
      <Icon size={13} className={meta.tone} />
    </span>
  )
}

/**
 * Whether this guest opened their invitation inside Aeino.
 *
 * This is the closest thing to a read receipt the invitation feature has, and
 * it is worth showing precisely because the tick beside it is not one:
 * `sent` says the SMS operator accepted the submission, and nothing ever comes
 * back to say a person saw it. An open does.
 *
 * Three states, and the middle one is the reason this is a separate mark rather
 * than a sixth `status`:
 *   - nothing rendered — the guest holds no Aeino account, so there was never
 *     an in-app copy to open. Most guests. A "not read" icon here would read as
 *     "they ignored it", which is not what happened;
 *   - a hollow envelope — delivered to their inbox, not yet opened;
 *   - a filled open envelope — opened, with the date in the tooltip.
 */
function InAppReadMark({ recipient }: { recipient: Recipient }) {
  const { t } = useTranslation()
  if (!recipient.in_app_delivered_at) return null

  const read = recipient.in_app_read_at != null
  const label = read
    ? t('invite.list.in_app_read', { date: formatJalaliDateTime(recipient.in_app_read_at) })
    : t('invite.list.in_app_delivered')
  const Icon = read ? MailOpen : Mail
  return (
    <span title={label} aria-label={label} role="img" className="shrink-0 flex items-center">
      <Icon size={13} className={read ? 'text-emerald-600' : 'text-gray-300'} />
    </span>
  )
}

function ReadRow({
  recipient,
  rowNumber,
  busy,
  onEdit,
  onDelete,
}: {
  recipient: Recipient
  rowNumber: number
  busy: boolean
  onEdit: () => void
  onDelete: () => void
}) {
  const { t } = useTranslation()
  // A guest whose invitation has been acted on is a record of what the host
  // paid for, not a draft. Greying the row says so before the missing buttons
  // do, so the absence reads as "settled" rather than "the buttons failed to
  // render". The server enforces the same rule (409) — this only keeps the
  // host from being offered an action that cannot succeed.
  const locked = !isRecipientEditable(recipient.status)
  return (
    <tr
      className={`border-t border-gray-100 ${locked ? 'bg-gray-50/60' : 'hover:bg-amber-50/40'}`}
      title={locked ? t('invite.list.locked_hint') : undefined}
    >
      <td className="px-1.5 py-3 text-[11px] text-gray-400 tabular-nums">
        {formatNumber(rowNumber)}
      </td>
      <td className="px-1.5 py-3">
        <span className="flex items-center gap-1.5 min-w-0">
          <DispatchTick status={recipient.status} />
          <InAppReadMark recipient={recipient} />
          <span
            className={`truncate text-xs font-bold ${locked ? 'text-gray-400' : 'text-gray-900'}`}
          >
            {recipient.full_name}
          </span>
        </span>
      </td>
      <td
        className={`px-1.5 py-3 whitespace-nowrap text-[11px] tabular-nums ${
          locked ? 'text-gray-400' : 'text-gray-500'
        }`}
      >
        {formatPhoneForDisplay(recipient.phone)}
      </td>
      <td className="px-1.5 py-3">
        {busy ? (
          <Loader2 size={15} className="animate-spin text-gray-400" />
        ) : locked ? (
          <Lock size={13} className="text-gray-300" aria-label={t('invite.list.locked_hint')} />
        ) : (
          <div className="flex items-center gap-0.5">
            <button
              type="button"
              onClick={onEdit}
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-400 hover:text-primary hover:bg-gray-50"
              aria-label={t('buttons.edit')}
            >
              <Pencil size={14} />
            </button>
            <button
              type="button"
              onClick={onDelete}
              className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-400 hover:text-rose-600 hover:bg-rose-50"
              aria-label={t('buttons.delete')}
            >
              <Trash2 size={14} />
            </button>
          </div>
        )}
      </td>
    </tr>
  )
}

function EditRow({
  recipient,
  rowNumber,
  saving,
  onSave,
  onCancel,
}: {
  recipient: Recipient
  rowNumber: number
  saving: boolean
  onSave: (values: { full_name: string; phone: string }) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const [fullName, setFullName] = useState(recipient.full_name)
  const [phone, setPhone] = useState(recipient.phone)

  return (
    <tr className="border-t border-gray-100 bg-amber-50/40">
      <td className="px-1.5 py-2 text-[11px] text-gray-400 tabular-nums">
        {formatNumber(rowNumber)}
      </td>
      <td className="px-1.5 py-2">
        <input
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          aria-label={t('invite.manual.name_label')}
          placeholder={t('invite.manual.name_placeholder')}
          className="w-full bg-white border border-gray-200 rounded-lg px-2 py-1.5 text-xs focus:outline-none focus:border-primary"
        />
      </td>
      <td className="px-1.5 py-2">
        <input
          value={phone}
          onChange={(e) => setPhone(e.target.value)}
          inputMode="tel"
          dir="ltr"
          aria-label={t('invite.manual.phone_label')}
          placeholder={t('invite.manual.phone_placeholder')}
          className="w-full bg-white border border-gray-200 rounded-lg px-2 py-1.5 text-xs text-right tabular-nums focus:outline-none focus:border-primary"
        />
      </td>
      <td className="px-1.5 py-2">
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            onClick={() => onSave({ full_name: fullName, phone })}
            disabled={saving}
            className="w-8 h-8 flex items-center justify-center rounded-lg bg-primary text-primary-fg disabled:opacity-40"
            aria-label={t('buttons.save')}
          >
            {saving ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
          </button>
          <button
            type="button"
            onClick={onCancel}
            disabled={saving}
            className="w-8 h-8 flex items-center justify-center rounded-lg bg-gray-100 text-gray-600 disabled:opacity-40"
            aria-label={t('buttons.cancel')}
          >
            <X size={14} />
          </button>
        </div>
      </td>
    </tr>
  )
}
