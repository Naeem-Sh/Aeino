import { CheckCircle2, Clock, MinusCircle, XCircle } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import type { OrderListOut, RecipientStatus } from '@shared/types/invitation'

/**
 * The four statuses that mean something happened, in the order a host reads
 * them: what the operator took, what is still coming, what it refused, what
 * never got a turn.
 *
 * `sent` means the operator accepted the submission and the credit was spent —
 * not that the handset received it. Aeino collects no delivery receipt today
 * (product decision 1405/05/24: charge on acceptance, add DLR later), which is
 * why its label says «ثبت نزد اپراتور» rather than «ارسال شد».
 *
 * `pending` is deliberately absent. Every guest starts there, so before a send
 * it would be the only tile on the summary and a grey badge on every single row
 * — noise standing in for "nothing has happened yet", which the absence says
 * better.
 *
 * `skipped` sits beside `failed` rather than folded into it because they mean
 * opposite things: `failed` is a number the operator would not take and is not
 * actionable, `skipped` is credit that ran out and is fixed by buying another
 * package.
 *
 * One table, two consumers — the summary tiles and the tick beside each guest's
 * name. Sharing it is what keeps a row's icon and the tile counting that row
 * from ever disagreeing.
 */
export const DISPATCH_STATUSES = [
  { key: 'sent', icon: CheckCircle2, tone: 'text-emerald-600' },
  { key: 'queued', icon: Clock, tone: 'text-sky-600' },
  { key: 'failed', icon: XCircle, tone: 'text-rose-600' },
  { key: 'skipped', icon: MinusCircle, tone: 'text-gray-400' },
] as const satisfies readonly { key: RecipientStatus; icon: LucideIcon; tone: string }[]

export type DispatchStatus = (typeof DISPATCH_STATUSES)[number]['key']

export function dispatchStatusMeta(status: RecipientStatus) {
  return DISPATCH_STATUSES.find((s) => s.key === status)
}

/**
 * Whether any send has actually reached a guest yet.
 *
 * Not `some(count > 0)` over the raw counts: those include `pending`, which is
 * non-zero for every list that has ever had a guest on it. Gating on that
 * rendered an empty summary card — a heading and a credit line over nothing —
 * for every host who had not sent anything.
 */
export function hasDispatchActivity(counts: OrderListOut['status_counts']): boolean {
  return DISPATCH_STATUSES.some((s) => (counts[s.key] ?? 0) > 0)
}

/**
 * Whether the host may still edit or delete this guest.
 *
 * Mirrors `RECIPIENT_UNATTEMPTED_STATUSES` on the backend, which is the side
 * that enforces it — this only decides whether to draw the buttons, so that a
 * host is not offered an action the server will answer with a 409.
 *
 * `skipped` is editable and `failed` is not, for the reason the two statuses
 * exist separately: a skipped row never got an attempt (credit ran out first)
 * and is still simply waiting, while a failed one cost a message.
 */
export function isRecipientEditable(status: RecipientStatus): boolean {
  return status === 'pending' || status === 'skipped'
}
