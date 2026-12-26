import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import {
  CheckCheck,
  Gift,
  HandCoins,
  Inbox,
  Loader2,
  Mail,
  MailOpen,
  PartyPopper,
  Wallet,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import AccountMenu from '@shared/components/AccountMenu'
import EmptyState from '@shared/ui/EmptyState'
import { formatJalaliDateTime, formatNumber } from '@shared/utils/format'
import { useInboxActions, useInboxQuery } from '@shared/hooks/useInbox'
import type { InboxMessage } from '@shared/types/notification'

/**
 * How each kind of message introduces itself.
 *
 * The body is admin-authored and says nothing about what *sort* of message it
 * is — «دعوتید به عروسی…» reads the same whether it arrived as an invitation or
 * as part of a receipt. The heading and icon supply that, and they are keyed on
 * `trigger_code` rather than parsed out of the text, which no amount of template
 * editing can break.
 *
 * An unlisted code falls back to the generic heading. That is deliberate: a new
 * trigger added on the backend should show up in the inbox looking plain, never
 * with a raw `gift_paid.honoree` where a title belongs.
 */
const TRIGGER_META: Record<string, { i18nKey: string; Icon: LucideIcon }> = {
  'invitation.guest': { i18nKey: 'inbox.kind.invitation', Icon: Mail },
  'gift_paid.payer': { i18nKey: 'inbox.kind.gift_paid_payer', Icon: HandCoins },
  'gift_paid.host': { i18nKey: 'inbox.kind.gift_paid_host', Icon: Gift },
  'gift_paid.honoree': { i18nKey: 'inbox.kind.gift_paid_honoree', Icon: Gift },
  'gift_failed.payer': { i18nKey: 'inbox.kind.gift_failed', Icon: HandCoins },
  'gift_refunded.payer': { i18nKey: 'inbox.kind.gift_refunded', Icon: HandCoins },
  'settlement_paid.host': { i18nKey: 'inbox.kind.settlement_paid', Icon: Wallet },
  'settlement_failed.host': { i18nKey: 'inbox.kind.settlement_failed', Icon: Wallet },
  'ceremony.published.host': { i18nKey: 'inbox.kind.ceremony_published', Icon: PartyPopper },
}

function MessageCard({
  message,
  onOpen,
  busy,
}: {
  message: InboxMessage
  onOpen: () => void
  busy: boolean
}) {
  const { t } = useTranslation()
  const navigate = useNavigate()

  const meta = TRIGGER_META[message.trigger_code]
  const Icon = meta?.Icon ?? Mail
  const heading = t(meta?.i18nKey ?? 'inbox.kind.generic')
  // Only an in-app message can be unread — an SMS reached the handset, and
  // claiming otherwise on this screen would be a claim we cannot make.
  const unread = message.channel === 'in_app' && message.read_at == null
  // An invitation is worth nothing without a way to reach the ceremony, and the
  // short code is the only identifier the public page answers to.
  const ceremonyLink = message.ceremony_short_code

  return (
    <article
      className={`rounded-2xl border p-4 shadow-sm transition-colors ${
        unread ? 'bg-amber-50/70 border-primary/30' : 'bg-white border-gray-100'
      }`}
    >
      <div className="flex items-start gap-3">
        <span
          aria-hidden
          className={`w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0 ${
            unread ? 'bg-primary text-primary-fg' : 'bg-gray-100 text-gray-400'
          }`}
        >
          <Icon size={17} />
        </span>

        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-xs font-bold text-gray-900">{heading}</h2>
            {/* Shape as well as colour — the project standard is that colour
                never carries state on its own. */}
            {unread && (
              <span className="inline-flex items-center gap-1 text-[10px] font-bold text-primary bg-amber-100 rounded-full px-2 py-0.5">
                <span aria-hidden className="w-1.5 h-1.5 rounded-full bg-primary" />
                {t('inbox.unread_badge')}
              </span>
            )}
          </div>

          {message.ceremony_title && (
            <p className="text-[11px] text-gray-400 truncate mt-0.5">{message.ceremony_title}</p>
          )}

          {/* `whitespace-pre-line` because the templates carry real newlines —
              the invitation body puts the link on its own line. */}
          <p className="mt-2 text-sm text-gray-800 leading-relaxed whitespace-pre-line break-words">
            {message.body}
          </p>

          <p className="mt-2 text-[11px] text-gray-400">
            {formatJalaliDateTime(message.created_at)}
          </p>

          <div className="mt-3 flex items-center gap-2 flex-wrap">
            {ceremonyLink && (
              <button
                type="button"
                onClick={() => {
                  if (unread) onOpen()
                  navigate(`/ceremony/${ceremonyLink}`)
                }}
                className="text-xs font-bold text-primary bg-amber-50 rounded-xl px-3 py-1.5 active:scale-95 transition-transform"
              >
                {t('inbox.open_ceremony')}
              </button>
            )}
            {unread && (
              <button
                type="button"
                onClick={onOpen}
                disabled={busy}
                className="inline-flex items-center gap-1.5 text-xs font-bold text-gray-500 rounded-xl px-3 py-1.5 hover:bg-gray-50 disabled:opacity-50"
              >
                {busy ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <MailOpen size={13} />
                )}
                {t('inbox.mark_read')}
              </button>
            )}
          </div>
        </div>
      </div>
    </article>
  )
}

/**
 * «دعوت‌نامه‌ها و پیام‌ها» — everything Aeino has ever sent this account.
 *
 * Both channels are listed together on purpose. From the reader's side an SMS
 * they received and an invitation delivered inside the app are one thing, and
 * splitting them into two tabs would ask them to know which transport carried
 * what — which they have no way to know and no reason to care about.
 */
export default function InboxPage() {
  const { t } = useTranslation()
  const [page, setPage] = useState(1)
  const inboxQuery = useInboxQuery(page)
  const { markRead, markAllRead } = useInboxActions()

  const data = inboxQuery.data
  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 grid grid-cols-3 items-center">
        <AccountMenu />
        <h1 className="text-sm font-bold text-gray-900 text-center truncate">{t('inbox.title')}</h1>
        <div />
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {data && data.unread > 0 && (
          <div className="flex items-center justify-between gap-3 bg-white rounded-2xl border border-gray-100 px-4 py-3">
            <p className="text-xs text-gray-600">
              {t('inbox.unread_summary', { unreadCount: formatNumber(data.unread) })}
            </p>
            <button
              type="button"
              onClick={() => markAllRead.mutate()}
              disabled={markAllRead.isPending}
              className="inline-flex items-center gap-1.5 text-xs font-bold text-primary disabled:opacity-50 flex-shrink-0"
            >
              {markAllRead.isPending ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <CheckCheck size={14} />
              )}
              {t('inbox.mark_all_read')}
            </button>
          </div>
        )}

        {inboxQuery.isLoading ? (
          <div className="flex justify-center py-12">
            <Loader2 size={28} className="text-primary animate-spin" />
          </div>
        ) : !data || data.total === 0 ? (
          <div className="bg-white rounded-2xl border border-gray-100">
            <EmptyState
              Icon={Inbox}
              title={t('inbox.empty')}
              description={t('inbox.empty_desc')}
            />
          </div>
        ) : (
          <div className="space-y-3">
            {data.items.map((message) => (
              <MessageCard
                key={message.id}
                message={message}
                busy={markRead.isPending && markRead.variables === message.id}
                onOpen={() => markRead.mutate(message.id)}
              />
            ))}
          </div>
        )}

        {data && data.total > data.page_size && (
          <div className="flex items-center justify-center gap-3 pt-2">
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="text-sm text-primary font-semibold disabled:opacity-30"
            >
              {t('inbox.page_older')}
            </button>
            <span className="text-xs text-gray-400">
              {t('inbox.page_info', { page: formatNumber(page), total: formatNumber(totalPages) })}
            </span>
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="text-sm text-primary font-semibold disabled:opacity-30"
            >
              {t('inbox.page_newer')}
            </button>
          </div>
        )}
      </main>
    </div>
  )
}
