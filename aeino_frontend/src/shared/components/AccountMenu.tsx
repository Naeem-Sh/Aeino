import { useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { useQueryClient } from '@tanstack/react-query'
import { CalendarDays, Gift, Home, LogOut, Mail, User, Wallet, X } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { publicApi } from '@api'
import { useAuthContext } from '@providers/AuthProvider'
import { useUnreadCountQuery } from '@shared/hooks/useInbox'
import { clearCeremonyWizardStorage } from '@shared/utils/wizardDraftStorage'
import { formatNumber } from '@shared/utils/format'
import { formatPhoneForDisplay } from '@shared/utils/phone'

interface MenuItemConfig {
  key: string
  to: string
  labelKey: string
  Icon: LucideIcon
  /** Show the unread-message count beside this row. Only the inbox does. */
  showsUnread?: boolean
}

// The inbox sits directly above the wallet: those two are the only entries that
// can be *waiting* for the user, and the one that can arrive unprompted goes
// first.
const MENU_ITEMS: MenuItemConfig[] = [
  { key: 'home', to: '/dashboard', labelKey: 'account_menu.home', Icon: Home },
  { key: 'inbox', to: '/inbox', labelKey: 'account_menu.inbox', Icon: Mail, showsUnread: true },
  { key: 'wallet', to: '/wallet', labelKey: 'account_menu.wallet', Icon: Wallet },
  { key: 'gifts', to: '/gifts/my', labelKey: 'account_menu.my_gifts', Icon: Gift },
  { key: 'ceremonies', to: '/ceremonies', labelKey: 'account_menu.my_ceremonies', Icon: CalendarDays },
]

// Past this, the badge would outgrow the avatar it sits on. The exact number
// stops mattering long before then — «۹+» and «۴۷» prompt the same action.
const UNREAD_BADGE_CAP = 9

/**
 * Three parallel bars that morph into an X once the drawer opens (mirrors the
 * drawer's own close icon). Base position is set via `top` (not transform) so
 * framer-motion's own transform animation (rotate/y) never fights a Tailwind
 * translate class.
 */
function MenuGlyph({ open }: { open: boolean }) {
  return (
    <span className="relative w-4 h-4 flex-shrink-0" aria-hidden="true">
      <motion.span
        className="absolute left-0 top-[3px] h-0.5 w-4 rounded-full bg-primary-fg"
        animate={open ? { y: 4, rotate: 45 } : { y: 0, rotate: 0 }}
        transition={{ duration: 0.25, ease: 'easeInOut' }}
      />
      <motion.span
        className="absolute left-0 top-[7px] h-0.5 w-4 rounded-full bg-primary-fg"
        animate={open ? { opacity: 0, scaleX: 0 } : { opacity: 1, scaleX: 1 }}
        transition={{ duration: 0.15, ease: 'easeInOut' }}
      />
      <motion.span
        className="absolute left-0 top-[11px] h-0.5 w-4 rounded-full bg-primary-fg"
        animate={open ? { y: -4, rotate: -45 } : { y: 0, rotate: 0 }}
        transition={{ duration: 0.25, ease: 'easeInOut' }}
      />
    </span>
  )
}

/**
 * Top-right account entry point (Divar-style): a circular avatar that opens a
 * right-side drawer with the host's identity + shortcuts, or a plain login
 * button when no session exists. Self-contained — reads auth state directly
 * from AuthProvider so any header can drop it in without prop wiring.
 */
export default function AccountMenu() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { user, setUser } = useAuthContext()
  // Gated on a session inside the hook, so this is a no-op on the public pages
  // that render the login button instead of an avatar.
  const unread = useUnreadCountQuery().data?.unread ?? 0
  const [open, setOpen] = useState(false)
  const [loggingOut, setLoggingOut] = useState(false)
  const titleId = useId()
  const triggerRef = useRef<HTMLButtonElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  // Escape + body scroll-lock while the drawer is open (QrShareModal pattern).
  useEffect(() => {
    if (!open) return
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [open])

  // Return focus to the avatar trigger once the drawer closes.
  useEffect(() => {
    if (!open) triggerRef.current?.focus()
  }, [open])

  async function handleLogout(): Promise<void> {
    setLoggingOut(true)
    try {
      await publicApi.post('/auth/logout', {})
    } catch {
      // clear local state regardless
    }
    setUser(null)
    // Clears every cached query (profile, bank-cards, ceremonies, …) so the
    // next user to log in on this tab never sees a stale cross-account value.
    queryClient.clear()
    clearCeremonyWizardStorage()
    setOpen(false)
    navigate('/', { replace: true })
  }

  if (!user) {
    return (
      <button
        type="button"
        onClick={() => navigate('/login')}
        className="px-4 py-2 rounded-xl bg-primary text-primary-fg text-sm font-bold active:scale-95 transition-transform"
      >
        {t('account_menu.login_cta')}
      </button>
    )
  }

  const initial = user.full_name?.trim().charAt(0) ?? ''

  return (
    <>
      {/* `relative` on a wrapper rather than on the button: the button is a
          flex centring box for the glyph, and anchoring the badge to it would
          make the badge a flex item competing for that centre. */}
      <div className="relative flex-shrink-0">
        <button
          ref={triggerRef}
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-label={
            unread > 0
              ? t('account_menu.open_label_unread', { unreadCount: formatNumber(unread) })
              : t('account_menu.open_label')
          }
          className="w-10 h-10 rounded-full bg-primary text-primary-fg flex items-center justify-center font-black text-sm shadow-sm active:scale-95 transition-transform"
        >
          <MenuGlyph open={open} />
        </button>

        {/* The notification dot. Hidden while the drawer is open — the user is
            already looking at the list it points to, and the glyph underneath
            has become a close button.

            `aria-hidden`: the count is already in the trigger's own label, and
            announcing it twice is how a screen reader turns one badge into two
            pieces of news. */}
        {unread > 0 && !open && (
          <span
            aria-hidden
            className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 rounded-full bg-rose-500 text-white text-[10px] font-black leading-none flex items-center justify-center ring-2 ring-white tabular-nums"
          >
            {unread > UNREAD_BADGE_CAP
              ? `${formatNumber(UNREAD_BADGE_CAP)}+`
              : formatNumber(unread)}
          </span>
        )}
      </div>

      <AnimatePresence>
        {open && (
          <motion.div
            key="account-menu-backdrop"
            className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            onClick={() => setOpen(false)}
          >
            <motion.div
              role="dialog"
              aria-modal="true"
              aria-labelledby={titleId}
              dir="rtl"
              onClick={(e) => e.stopPropagation()}
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ type: 'tween', duration: 0.25, ease: 'easeOut' }}
              className="absolute inset-y-0 right-0 w-[85vw] max-w-[340px] bg-white shadow-xl flex flex-col"
              style={{
                paddingTop: 'env(safe-area-inset-top)',
                paddingBottom: 'env(safe-area-inset-bottom)',
              }}
            >
              {/* header: avatar + name + phone */}
              <div className="flex items-center justify-between gap-2 px-5 pt-5 pb-4 border-b border-gray-100">
                <div className="flex items-center gap-3 min-w-0">
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false)
                      navigate('/profile')
                    }}
                    aria-label={t('account_menu.view_profile')}
                    className="w-12 h-12 rounded-full bg-primary text-primary-fg flex items-center justify-center font-black text-lg flex-shrink-0 hover:opacity-90 active:scale-95 transition"
                  >
                    {initial || <User size={20} />}
                  </button>
                  <div className="min-w-0">
                    <button
                      type="button"
                      id={titleId}
                      onClick={() => {
                        setOpen(false)
                        navigate('/profile')
                      }}
                      className="text-sm font-bold text-gray-900 truncate hover:text-primary hover:underline transition-colors text-right block max-w-full"
                    >
                      {user.full_name || t('account_menu.name_placeholder')}
                    </button>
                    <p className="text-xs text-gray-400 mt-0.5 tabular-nums" dir="ltr">
                      {formatPhoneForDisplay(user.phone)}
                    </p>
                  </div>
                </div>
                <button
                  ref={closeRef}
                  type="button"
                  onClick={() => setOpen(false)}
                  aria-label={t('buttons.close')}
                  className="w-9 h-9 flex items-center justify-center rounded-xl hover:bg-gray-100 transition-colors flex-shrink-0"
                >
                  <X size={18} className="text-gray-500" />
                </button>
              </div>

              {/* nav items — logout sits right after ceremonies, inside the same list */}
              <nav className="flex-1 px-3 py-3 space-y-1 overflow-y-auto">
                {MENU_ITEMS.map(({ key, to, labelKey, Icon, showsUnread }) => {
                  const badge = showsUnread ? unread : 0
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => {
                        setOpen(false)
                        navigate(to)
                      }}
                      className="w-full flex items-center gap-3 px-3 py-3 rounded-xl text-gray-700 hover:bg-gray-50 transition-colors text-sm font-medium"
                    >
                      <Icon size={18} className={badge > 0 ? 'text-primary' : 'text-gray-400'} />
                      <span className="flex-1 text-right">{t(labelKey)}</span>
                      {badge > 0 && (
                        <span className="min-w-[20px] h-5 px-1.5 rounded-full bg-rose-500 text-white text-[10px] font-black leading-none flex items-center justify-center tabular-nums">
                          {t('account_menu.unread_count', {
                            unreadCount: formatNumber(badge),
                          })}
                        </span>
                      )}
                    </button>
                  )
                })}
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  disabled={loggingOut}
                  className="w-full flex items-center gap-3 px-3 py-3 rounded-xl text-red-500 hover:bg-red-50 transition-colors text-sm font-medium disabled:opacity-50"
                >
                  <LogOut size={18} />
                  {t('account_menu.logout')}
                </button>
              </nav>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  )
}
