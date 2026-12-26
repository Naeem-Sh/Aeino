import { useMemo, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  ChevronDown,
  ChevronLeft,
  EyeOff,
  Gift,
  Loader2,
  Lock,
  Receipt,
  Search,
} from 'lucide-react'

import { publicApi } from '@api/client'
import { useAuthContext } from '@providers/AuthProvider'
import {
  formatJalaliDate,
  formatJalaliDateShort,
  formatNumber,
  formatToman,
  toLatinDigits,
} from '@shared/utils/format'
import AccountMenu from '@shared/components/AccountMenu'
import Money from '@shared/ui/Money'
import EmptyState from '@shared/ui/EmptyState'

// ─── types — mirror backend ADR 0021 schemas ──────────────────────────────────

interface MyGiftItemFull {
  is_redacted: false
  id: number
  ceremony_id: number
  ceremony_title: string
  ceremony_host_name: string
  amount: number
  commission_amount: number
  total_paid: number
  honoree_name: string
  is_proxy_gift: boolean
  status: string
  paid_at: string | null
  refunded_at: string | null
  created_at: string
}

interface MyGiftItemRedacted {
  is_redacted: true
  id: number
}

type MyGiftItem = MyGiftItemFull | MyGiftItemRedacted

/**
 * `direct` / `proxy` split on `is_proxy_gift`, same axis GiftTable's honoree
 * sub-line already reports per-row. A redacted row's `is_proxy_gift` is
 * unknown, so it matches neither tab — same treatment `haystack` gives it
 * under search.
 */
type ProxyFilter = 'all' | 'direct' | 'proxy'

interface MyGiftPageOut {
  items: MyGiftItem[]
  total: number
  page: number
  page_size: number
}

interface ConsentStatus {
  state: 'not_asked' | 'show_all' | 'blur_pre_reg' | 'revealed'
  pre_registration_count: number
}

// ─── search ──────────────────────────────────────────────────────────────────

/**
 * Everything a row can be matched on, normalised once per row.
 *
 * Digits are folded to Latin on both sides so a query typed with a Persian
 * keyboard (۲۵۰) matches an amount rendered in Persian digits, and vice versa.
 */
function haystack(gift: MyGiftItemFull): string {
  return toLatinDigits(
    [
      gift.ceremony_title,
      gift.ceremony_host_name,
      gift.honoree_name,
      formatToman(gift.amount),
      formatJalaliDate(gift.paid_at ?? gift.created_at),
    ].join(' '),
  ).toLowerCase()
}

// ─── rows ────────────────────────────────────────────────────────────────────

function RedactedSection({ count }: { count: number }) {
  const { t } = useTranslation()
  return (
    <tbody className="bg-gray-50/70">
      <tr>
        <td colSpan={4} className="px-3 pb-1 pt-3">
          <span className="flex items-center gap-1.5 text-[10px] font-bold text-gray-400">
            <Lock size={11} strokeWidth={2.5} className="flex-shrink-0" />
            {t('myGifts.redacted_section')}
          </span>
        </td>
      </tr>
      {Array.from({ length: count }, (_, i) => (
        <tr key={i}>
          <td className="px-1.5 pb-3 text-center align-middle">
            <span className="inline-block h-[18px] w-[18px] rounded-full border border-dashed border-gray-300" />
          </td>
          <td colSpan={3} className="pb-3 pl-3 pr-2">
            <span className="block h-6 rounded-md bg-gradient-to-l from-gray-200/80 to-gray-100/60" />
          </td>
        </tr>
      ))}
    </tbody>
  )
}

/**
 * A single gift's primary cell, doubling as the link to its post-payment
 * receipt (`/gifts/receipt?gift_id=`) — the same confirmation the payer saw
 * when the gateway returned. Only a `paid` gift has a receipt; anything else
 * stays plain text.
 */
function ReceiptTitle({ gift, text }: { gift: MyGiftItemFull; text: string }) {
  const { t } = useTranslation()
  const base = 'block truncate text-xs font-bold'
  if (gift.status !== 'paid') {
    return <span className={`${base} text-gray-900`}>{text}</span>
  }
  return (
    <Link
      to={`/gifts/receipt?gift_id=${gift.id}`}
      aria-label={t('myGifts.view_receipt_aria', { title: text })}
      className={`${base} text-primary-dark hover:underline`}
    >
      {text}
    </Link>
  )
}

// ─── ceremony grouping (همه + پرداخت بجای دیگران tabs) ────────────────────────

/**
 * Both the «همه» and «پرداخت بجای دیگران» tabs fold every row under a
 * per-ceremony header — count and summed amount on the header itself —
 * instead of repeating the ceremony title down every row. Groups start
 * collapsed so a tab opens as a scannable list of ceremonies; the payer
 * expands the ones they want to read row by row. The «مستقیم» tab skips
 * grouping entirely: a direct payer has at most one gift per ceremony most of
 * the time, so it merges instead (see `DirectMergedRow`) rather than hiding a
 * single row behind an extra header.
 */
interface CeremonyGroup {
  ceremonyId: number
  ceremonyTitle: string
  hostName: string
  items: MyGiftItemFull[]
  totalAmount: number
}

function groupByCeremony(items: MyGiftItem[]): CeremonyGroup[] {
  const groups: CeremonyGroup[] = []
  const byId = new Map<number, CeremonyGroup>()
  for (const item of items) {
    // Proxy rows are never redacted (a redacted row's proxy flag is unknown, so
    // it is filtered out of the proxy tab upstream); the guard keeps the types
    // honest regardless.
    if (item.is_redacted) continue
    let group = byId.get(item.ceremony_id)
    if (!group) {
      group = {
        ceremonyId: item.ceremony_id,
        ceremonyTitle: item.ceremony_title,
        hostName: item.ceremony_host_name,
        items: [],
        totalAmount: 0,
      }
      byId.set(item.ceremony_id, group)
      groups.push(group)
    }
    group.items.push(item)
    group.totalAmount += item.amount
  }
  return groups
}

function GroupHeaderRow({
  group,
  expanded,
  onToggle,
}: {
  group: CeremonyGroup
  expanded: boolean
  onToggle: () => void
}) {
  const { t } = useTranslation()
  const Chevron = expanded ? ChevronDown : ChevronLeft
  return (
    <tr
      role="button"
      tabIndex={0}
      aria-expanded={expanded}
      aria-label={t('myGifts.group_toggle_aria', { title: group.ceremonyTitle })}
      onClick={onToggle}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onToggle()
        }
      }}
      className={`cursor-pointer select-none focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary ${
        expanded ? 'bg-amber-50 hover:bg-amber-100/70' : 'bg-white hover:bg-amber-50/50'
      }`}
    >
      <td
        className={`px-1.5 py-3 text-center align-middle ${
          expanded
            ? 'shadow-[inset_-3px_0_0_var(--brand-primary,#C49A3C)]'
            : 'shadow-[inset_-3px_0_0_theme(colors.amber.300)]'
        }`}
      >
        <span
          className={`inline-flex h-5 w-5 items-center justify-center rounded-full ${
            expanded
              ? 'bg-primary text-primary-fg'
              : 'border border-amber-200 text-amber-700'
          }`}
        >
          <Chevron size={13} strokeWidth={2.5} aria-hidden />
        </span>
      </td>
      <td className="px-1.5 py-3">
        <span className="block truncate text-[13px] font-black text-gray-900">
          {group.ceremonyTitle}
        </span>
        {group.hostName.trim() && (
          <span className="mt-0.5 block truncate text-[11px] text-gray-500">
            {t('myGifts.hosted_by', { host: group.hostName })}
          </span>
        )}
        <span
          className={`mt-1 inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-bold ${
            expanded
              ? 'border-amber-200 bg-white/80 text-amber-800'
              : 'border-gray-200 bg-gray-50 text-gray-500'
          }`}
        >
          {t('myGifts.group_gift_count', {
            giftCount: formatNumber(group.items.length),
          })}
        </span>
      </td>
      <td className="px-1.5 py-3">
        <Money
          rials={group.totalAmount}
          withUnit
          className="text-[13px] font-black text-gray-900 tabular-nums"
        />
      </td>
      <td className="px-1.5 py-3" aria-hidden />
    </tr>
  )
}

function GroupMemberRow({
  gift,
  rowNumber,
  isLast,
}: {
  gift: MyGiftItemFull
  rowNumber: number
  isLast: boolean
}) {
  return (
    <tr className="bg-amber-50/25 hover:bg-amber-50/60">
      <td
        className={`relative px-1.5 py-2.5 text-center align-middle before:absolute before:top-0 before:right-[calc(50%-0.75px)] before:w-[1.5px] before:bg-amber-400/45 before:content-[''] ${
          isLast ? 'before:bottom-1/2' : 'before:bottom-0'
        }`}
      >
        <span className="relative z-[1] inline-flex h-[18px] w-[18px] items-center justify-center rounded-full border-[1.5px] border-amber-300 bg-white text-[9px] font-bold text-primary-dark tabular-nums">
          {formatNumber(rowNumber)}
        </span>
      </td>
      {/* The ceremony is now the group header, so the honouree is what tells one
          proxy payment apart from the next within it — and doubles as the link
          to that payment's receipt. */}
      <td className="py-2.5 pl-1.5 pr-5">
        <ReceiptTitle gift={gift} text={gift.honoree_name} />
      </td>
      <td className="px-1.5 py-2.5">
        <Money
          rials={gift.amount}
          withUnit
          className="text-xs font-semibold text-gray-600 tabular-nums"
        />
      </td>
      <td
        className="px-1.5 py-2.5 whitespace-nowrap text-[11px] text-gray-400 tabular-nums"
        title={formatJalaliDate(gift.paid_at ?? gift.created_at)}
      >
        {formatJalaliDateShort(gift.paid_at ?? gift.created_at)}
      </td>
    </tr>
  )
}

/**
 * A single ceremony group's member row in the «همه» tab. Unlike
 * `GroupMemberRow` (the «پرداخت بجای دیگران» tab, where every group member is
 * a proxy gift), a «همه» group mixes direct and proxy gifts — but both shapes
 * read the same way here: `honoree_name` is who the gift is for, and on a
 * direct gift that already IS the payer. The payer's own name never appears
 * on a proxy row — the honouree it was paid for is what identifies the row.
 */
function AllGroupMemberRow({
  gift,
  rowNumber,
  isLast,
}: {
  gift: MyGiftItemFull
  rowNumber: number
  isLast: boolean
}) {
  return (
    <tr className="bg-amber-50/25 hover:bg-amber-50/60">
      <td
        className={`relative px-1.5 py-2.5 text-center align-middle before:absolute before:top-0 before:right-[calc(50%-0.75px)] before:w-[1.5px] before:bg-amber-400/45 before:content-[''] ${
          isLast ? 'before:bottom-1/2' : 'before:bottom-0'
        }`}
      >
        <span className="relative z-[1] inline-flex h-[18px] w-[18px] items-center justify-center rounded-full border-[1.5px] border-amber-300 bg-white text-[9px] font-bold text-primary-dark tabular-nums">
          {formatNumber(rowNumber)}
        </span>
      </td>
      <td className="py-2.5 pl-1.5 pr-5">
        <ReceiptTitle gift={gift} text={gift.honoree_name} />
      </td>
      <td className="px-1.5 py-2.5">
        <Money
          rials={gift.amount}
          withUnit
          className="text-xs font-semibold text-gray-600 tabular-nums"
        />
      </td>
      <td
        className="px-1.5 py-2.5 whitespace-nowrap text-[11px] text-gray-400 tabular-nums"
        title={formatJalaliDate(gift.paid_at ?? gift.created_at)}
      >
        {formatJalaliDateShort(gift.paid_at ?? gift.created_at)}
      </td>
    </tr>
  )
}

/**
 * One ceremony's direct (self-name) gifts folded into a single summed line —
 * no drill-down, unlike the proxy groups. Two payments a payer made to the same
 * ceremony under their own name are otherwise two near-identical rows that read
 * as a duplicate; here they read as one contribution, with a receipt link per
 * payment stacked under the title. A ceremony with a single direct gift renders
 * as an ordinary one-gift row (the sum is the gift, the title is its receipt
 * link).
 */
function DirectMergedRow({
  group,
  rowNumber,
}: {
  group: CeremonyGroup
  rowNumber: number
}) {
  const { t } = useTranslation()
  const count = group.items.length
  const first = group.items[0]
  const latest = group.items.reduce<string>((acc, g) => {
    const when = g.paid_at ?? g.created_at
    return when > acc ? when : acc
  }, '')
  return (
    <tr className="border-t border-gray-100 hover:bg-amber-50/40">
      <td className="px-1.5 py-3 text-center align-top shadow-[inset_-3px_0_0_theme(colors.amber.300)]">
        <span className="mt-0.5 inline-flex h-[18px] w-[18px] items-center justify-center rounded-full border-[1.5px] border-amber-300 bg-white text-[9px] font-bold text-primary-dark tabular-nums">
          {formatNumber(rowNumber)}
        </span>
      </td>
      <td className="px-1.5 py-3">
        {/* One gift → the title is its own receipt link, like every other row.
            Several → the title stays a plain heading and each payment gets its
            own receipt link stacked below, so both receipts are reachable. */}
        {count === 1 && first ? (
          <ReceiptTitle gift={first} text={group.ceremonyTitle} />
        ) : (
          <span className="block truncate text-[13px] font-black text-gray-900">
            {group.ceremonyTitle}
          </span>
        )}
        {/* On this tab every gift is the payer's own — that's what «پرداخت‌های
            خودم» means — so repeating their own name added nothing. The host
            name is what's actually useful here; every merged item shares the
            same ceremony, so the first one's host stands for all. */}
        {group.hostName.trim() && (
          <span className="mt-0.5 block truncate text-[11px] text-gray-500">
            {t('myGifts.hosted_by', { host: group.hostName })}
          </span>
        )}
        {count > 1 && (
          <div className="mt-2 space-y-1.5 border-r border-dashed border-amber-300/70 pr-3">
            {group.items.map(g =>
              g.status === 'paid' ? (
                <Link
                  key={g.id}
                  to={`/gifts/receipt?gift_id=${g.id}`}
                  className="flex items-center gap-1.5 text-[11px] font-semibold text-primary-dark hover:underline"
                >
                  <Receipt size={11} className="flex-shrink-0" />
                  <span>{t('myGifts.view_receipt')}</span>
                  <Money rials={g.amount} withUnit className="text-gray-400" />
                </Link>
              ) : (
                <span
                  key={g.id}
                  className="flex items-center gap-1.5 text-[11px] text-gray-400"
                >
                  <Receipt size={11} className="flex-shrink-0" />
                  <Money rials={g.amount} withUnit />
                </span>
              ),
            )}
          </div>
        )}
      </td>
      <td className="px-1.5 py-3">
        <Money
          rials={group.totalAmount}
          withUnit
          className="text-[13px] font-black text-gray-900 tabular-nums"
        />
      </td>
      <td
        className="px-1.5 py-3 whitespace-nowrap text-[11px] text-gray-400 tabular-nums"
        title={formatJalaliDate(latest)}
      >
        {formatJalaliDateShort(latest)}
      </td>
    </tr>
  )
}

// ─── page ────────────────────────────────────────────────────────────────────

export default function MyGiftsPage() {
  const navigate = useNavigate()
  const { t } = useTranslation()
  const { user } = useAuthContext()
  const [search, setSearch] = useState('')
  const [proxyFilter, setProxyFilter] = useState<ProxyFilter>('all')
  const [expandedGroups, setExpandedGroups] = useState<Set<number>>(new Set())

  const giftsQuery = useQuery<MyGiftPageOut>({
    queryKey: ['gift', 'my'],
    queryFn: () =>
      publicApi.get<MyGiftPageOut>('/gifts/my').then((r) => r.data),
    enabled: !!user,
  })

  const statusQuery = useQuery<ConsentStatus>({
    queryKey: ['profile', 'gift-history', 'status'],
    queryFn: () =>
      publicApi
        .get<ConsentStatus>('/profile/gift-history/status')
        .then((r) => r.data),
    enabled: !!user,
    staleTime: 60_000,
  })

  const items = useMemo(
    () => giftsQuery.data?.items ?? [],
    [giftsQuery.data],
  )

  const proxyCounts = useMemo<Record<ProxyFilter, number>>(() => {
    let direct = 0
    let proxy = 0
    for (const item of items) {
      if (item.is_redacted) continue
      if (item.is_proxy_gift) proxy += 1
      else direct += 1
    }
    return { all: items.length, direct, proxy }
  }, [items])

  const filtered = useMemo(() => {
    let result = items
    if (proxyFilter !== 'all') {
      result = result.filter(
        (item) =>
          !item.is_redacted &&
          (proxyFilter === 'proxy' ? item.is_proxy_gift : !item.is_proxy_gift),
      )
    }
    const q = toLatinDigits(search.trim()).toLowerCase()
    if (q) {
      // A redacted row carries no searchable field, so it can never match a
      // query — dropping it keeps the result set honest instead of padding it
      // with rows the user cannot read.
      result = result.filter(
        (item) => !item.is_redacted && haystack(item).includes(q),
      )
    }
    return result
  }, [items, proxyFilter, search])

  // Grouping is a rendering mode of a tab's filtered rows, not a new fetch.
  // Groups start collapsed so the tab opens as a scannable list of ceremonies
  // with their totals; the payer expands the ones they want to read row by
  // row. A live search must never hide a match behind a collapsed header, so
  // while a query is active every group renders expanded.
  const searchActive = search.trim().length > 0
  const proxyGroups = useMemo(
    () => (proxyFilter === 'proxy' ? groupByCeremony(filtered) : null),
    [proxyFilter, filtered],
  )
  // The all tab groups the same way the proxy tab does — a collapsible header
  // per ceremony — but a group here mixes both axes: a direct gift (payer's
  // own name) and a proxy gift (made «به نام» someone else) can sit side by
  // side under the same ceremony. `groupByCeremony` doesn't filter on
  // `is_proxy_gift`, so it already folds both kinds together; `AllGroupMemberRow`
  // is what tells one member row from the other.
  const allGroups = useMemo(
    () => (proxyFilter === 'all' ? groupByCeremony(filtered) : null),
    [proxyFilter, filtered],
  )
  // A redacted row carries no `ceremony_id` (its underlying gift is hidden
  // entirely), so it cannot join any group — it only ever appears in the all
  // tab (the direct/proxy filters already drop redacted rows), rendered below
  // the ceremony groups instead of inside one.
  const redactedItems = useMemo(
    () => (proxyFilter === 'all' ? filtered.filter((item) => item.is_redacted) : []),
    [proxyFilter, filtered],
  )
  // The direct tab merges each ceremony's own-name gifts into one summed row
  // (no expand) so a payer who gave twice to one ceremony sees one line, not a
  // seeming duplicate.
  const directGroups = useMemo(
    () => (proxyFilter === 'direct' ? groupByCeremony(filtered) : null),
    [proxyFilter, filtered],
  )

  function toggleGroup(ceremonyId: number) {
    setExpandedGroups((prev) => {
      const next = new Set(prev)
      if (next.has(ceremonyId)) next.delete(ceremonyId)
      else next.add(ceremonyId)
      return next
    })
  }

  /**
   * Shared by the all and proxy tabs — one collapsible `<tbody>` per
   * ceremony. Each tab renders its members differently (`AllGroupMemberRow`
   * vs. `GroupMemberRow`), so the member row is the caller's to supply.
   */
  function renderCeremonyGroups(
    groups: CeremonyGroup[],
    renderMember: (gift: MyGiftItemFull, index: number, isLast: boolean) => ReactNode,
  ) {
    return groups.map((group) => {
      const expanded = searchActive || expandedGroups.has(group.ceremonyId)
      return (
        <tbody key={group.ceremonyId} className="border-b-4 border-gray-100">
          <GroupHeaderRow
            group={group}
            expanded={expanded}
            onToggle={() => toggleGroup(group.ceremonyId)}
          />
          {expanded &&
            group.items.map((gift, index) =>
              renderMember(gift, index, index === group.items.length - 1),
            )}
        </tbody>
      )
    })
  }

  const PROXY_TABS: { key: ProxyFilter; label: string }[] = [
    { key: 'all', label: t('myGifts.filter_all') },
    { key: 'direct', label: t('myGifts.filter_direct') },
    { key: 'proxy', label: t('myGifts.filter_proxy') },
  ]

  if (!user) return null

  const status = statusQuery.data
  const showInfobar =
    status?.state === 'blur_pre_reg' && status.pre_registration_count > 0

  return (
    <div className="min-h-dvh pb-24 bg-paper" dir="rtl">
      <header className="sticky top-0 z-10 bg-white border-b border-gray-100 px-4 py-3 grid grid-cols-3 items-center">
        <AccountMenu />
        <h1 className="text-base font-bold text-gray-900 text-center truncate">
          {t('myGifts.title')}
        </h1>
        <div />
      </header>

      <main className="max-w-lg mx-auto px-4 py-5 space-y-4">
        {showInfobar && (
          <div className="bg-amber-50 border border-amber-200 rounded-2xl px-4 py-3 flex items-start gap-3">
            <EyeOff size={16} className="text-amber-600 flex-shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0">
              <p className="text-xs text-amber-800 leading-relaxed">
                {t('myGifts.redacted_infobar', {
                  count: status.pre_registration_count,
                })}
              </p>
              <Link
                to="/profile"
                className="inline-flex items-center gap-1.5 mt-1 text-xs text-amber-700 font-semibold hover:text-amber-900"
              >
                {t('myGifts.go_to_profile')}
                <ArrowLeft size={14} />
              </Link>
            </div>
          </div>
        )}

        {giftsQuery.isLoading ? (
          <div className="flex justify-center py-12">
            <Loader2 size={28} className="animate-spin text-primary" />
          </div>
        ) : items.length === 0 ? (
          <div className="bg-white rounded-2xl border border-gray-100">
            <EmptyState
              Icon={Gift}
              title={t('myGifts.empty')}
              description={t('myGifts.empty_desc')}
              action={{ label: t('myGifts.empty_cta'), onClick: () => navigate('/join') }}
            />
          </div>
        ) : (
          <>
            <div className="relative">
              <Search
                size={14}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none"
              />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t('myGifts.search_placeholder')}
                aria-label={t('myGifts.search_placeholder')}
                className="w-full bg-white border border-gray-200 rounded-xl pr-9 pl-4 py-2.5 text-sm text-gray-700 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-primary focus:border-transparent"
              />
            </div>

            {/* One line, shrunk to fit — not two lines. The three Persian
                labels + their count badges are wider than a ~۳۶۰px phone at the
                old `text-xs`/`px-3.5`, which is what forced the sideways scroll.
                Dropping to `text-[11px]` with tighter padding and a smaller badge
                lets all three sit on a single row on a typical phone. The
                `overflow-x-auto` stays only as a safety net for the very
                narrowest screens, where it scrolls rather than clipping the last
                tab. */}
            <div className="flex gap-1.5 overflow-x-auto pb-1 -mx-4 px-4">
              {PROXY_TABS.filter(
                (tab) => tab.key === 'all' || proxyCounts[tab.key] > 0,
              ).map((tab) => (
                <button
                  key={tab.key}
                  onClick={() => setProxyFilter(tab.key)}
                  className={`flex-shrink-0 flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                    proxyFilter === tab.key
                      ? 'bg-primary text-primary-fg'
                      : 'bg-white text-gray-600 border border-gray-200 hover:border-gray-300'
                  }`}
                >
                  {tab.label}
                  <span
                    className={`text-[9px] font-bold rounded-full px-1 py-0.5 min-w-[16px] text-center ${
                      proxyFilter === tab.key
                        ? 'bg-primary-dark text-primary-fg'
                        : 'bg-gray-100 text-gray-500'
                    }`}
                  >
                    {formatNumber(proxyCounts[tab.key])}
                  </span>
                </button>
              ))}
            </div>

            {filtered.length === 0 ? (
              <div className="bg-white rounded-2xl border border-gray-100 px-6 py-12 text-center">
                <p className="text-sm text-gray-500">
                  {t('myGifts.no_results')}
                </p>
              </div>
            ) : (
              <div className="bg-white rounded-2xl border border-gray-200 shadow-sm overflow-hidden">
                <table className="w-full table-fixed text-right border-collapse">
                  {/* `table-fixed` + a colgroup, not `min-w-` + auto layout:
                      with auto layout the columns size to their content, five
                      Persian columns intrinsically wanted ~۵۲۶px, and on a
                      ۳۶۰–۳۹۳px phone the date column simply fell off the right
                      edge — a reader who never thought to drag the table
                      sideways never saw it. Fixed layout makes the widths a
                      decision instead of an outcome: the two numeric columns
                      get exactly what they need to never wrap, and the two name
                      columns take the remainder and truncate. */}
                  <colgroup>
                    <col className="w-9" />
                    <col />
                    <col className="w-[7.5rem]" />
                    <col className="w-[4.25rem]" />
                  </colgroup>
                  <thead>
                    <tr className="border-b border-gray-200 bg-gray-50 text-[11px] font-semibold text-gray-500">
                      <th scope="col" className="px-1.5 py-2.5">
                        {t('myGifts.col_row')}
                      </th>
                      <th scope="col" className="px-1.5 py-2.5">
                        {t('myGifts.col_ceremony')}
                      </th>
                      <th scope="col" className="px-1.5 py-2.5">
                        {t('myGifts.col_amount')}
                      </th>
                      <th scope="col" className="px-1.5 py-2.5">
                        {t('myGifts.col_date')}
                      </th>
                    </tr>
                  </thead>
                  {proxyGroups ? (
                    renderCeremonyGroups(proxyGroups, (gift, index, isLast) => (
                      <GroupMemberRow
                        key={gift.id}
                        gift={gift}
                        rowNumber={index + 1}
                        isLast={isLast}
                      />
                    ))
                  ) : directGroups ? (
                    <tbody>
                      {directGroups.map((group, index) => (
                        <DirectMergedRow
                          key={group.ceremonyId}
                          group={group}
                          rowNumber={index + 1}
                        />
                      ))}
                    </tbody>
                  ) : allGroups ? (
                    <>
                      {renderCeremonyGroups(allGroups, (gift, index, isLast) => (
                        <AllGroupMemberRow
                          key={gift.id}
                          gift={gift}
                          rowNumber={index + 1}
                          isLast={isLast}
                        />
                      ))}
                      {redactedItems.length > 0 && (
                        <RedactedSection count={redactedItems.length} />
                      )}
                    </>
                  ) : null}
                </table>
              </div>
            )}

            <p className="text-xs text-gray-400 text-center">
              {t('myGifts.count_summary', {
                giftCount: formatNumber(filtered.length),
              })}
            </p>
          </>
        )}
      </main>
    </div>
  )
}
