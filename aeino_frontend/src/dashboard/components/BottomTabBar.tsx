import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router-dom'
import { CalendarDays, Gift, Home, User } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

interface TabConfig {
  key: string
  to: string
  i18nKey: string
  Icon: LucideIcon
  isActive: (pathname: string) => boolean
}

// Order is left→right in source; with dir="rtl" the layout mirrors so the
// first entry (home) lands on the right — the natural "starting" position in
// Persian reading order.
const TABS: TabConfig[] = [
  {
    key: 'home',
    to: '/dashboard',
    i18nKey: 'nav.home',
    Icon: Home,
    isActive: (p) => p === '/dashboard' || p === '/',
  },
  {
    key: 'ceremonies',
    to: '/ceremonies',
    i18nKey: 'nav.ceremonies',
    Icon: CalendarDays,
    isActive: (p) => p === '/ceremonies' || p.startsWith('/ceremonies/'),
  },
  {
    key: 'gifts',
    to: '/gifts/my',
    i18nKey: 'nav.gifts',
    Icon: Gift,
    isActive: (p) => p.startsWith('/gifts'),
  },
  {
    key: 'profile',
    to: '/profile',
    i18nKey: 'nav.profile',
    Icon: User,
    isActive: (p) => p === '/profile',
  },
]

export default function BottomTabBar() {
  const { t } = useTranslation()
  const { pathname } = useLocation()
  const navigate = useNavigate()

  return (
    <nav
      aria-label={t('nav.main_navigation')}
      className="fixed bottom-0 left-0 right-0 z-40 bg-white border-t border-gray-100 shadow-[0_-1px_3px_rgba(0,0,0,0.04)]"
      style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
    >
      <div className="max-w-lg mx-auto grid grid-cols-4">
        {TABS.map(({ key, to, i18nKey, Icon, isActive }) => {
          const active = isActive(pathname)
          return (
            <button
              key={key}
              type="button"
              onClick={() => navigate(to)}
              aria-current={active ? 'page' : undefined}
              className="relative flex flex-col items-center justify-center gap-0.5 py-2.5 min-h-[56px] transition-colors active:bg-gray-50"
            >
              {/* active indicator — small bar above the icon */}
              <span
                aria-hidden
                className={`absolute top-0 h-0.5 w-8 rounded-b-full transition-all ${
                  active ? 'bg-primary opacity-100' : 'opacity-0'
                }`}
              />
              <Icon
                size={22}
                strokeWidth={active ? 2.25 : 1.75}
                className={`transition-colors ${
                  active ? 'text-primary' : 'text-gray-400'
                }`}
              />
              <span
                className={`text-[11px] leading-tight transition-colors ${
                  active
                    ? 'text-primary font-bold'
                    : 'text-gray-400 font-medium'
                }`}
              >
                {t(i18nKey)}
              </span>
            </button>
          )
        })}
      </div>
    </nav>
  )
}
