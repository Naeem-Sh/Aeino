import { AnimatePresence, motion } from 'framer-motion'
import { Outlet, useLocation } from 'react-router-dom'

import BottomTabBar from '@dashboard/components/BottomTabBar'

const pageVariants = {
  initial: { opacity: 0, y: 10 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.2 } },
  exit: { opacity: 0, y: -6, transition: { duration: 0.15 } },
}

/**
 * Persistent shell for the logged-in dashboard surface: page content swaps
 * with a soft fade/slide while the BottomTabBar stays mounted so the user
 * never sees it flash between navigations. Pages inside this layout already
 * own their own header (back arrow + title) — the layout adds only the bar.
 */
export default function DashboardLayout() {
  const location = useLocation()
  return (
    <>
      {/* Clips the y:10 entry-animation bleed that causes a one-frame scrollbar
          flash. It must be `clip`, never `hidden`: `overflow: hidden` turns this
          div into a scroll container, and a scroll container is what every
          descendant `position: sticky` measures itself against. Because this one
          never scrolls (the window does), every page header inside — MyGifts,
          Profile, Wallet, Ceremonies, … — silently degraded to `static` and
          scrolled away with the content. `overflow: clip` clips the same bleed
          without becoming a scroll container, so the headers stick to the
          viewport again. */}
      <div className="overflow-clip">
        <AnimatePresence mode="wait">
          <motion.div
            key={location.pathname}
            variants={pageVariants}
            initial="initial"
            animate="animate"
            exit="exit"
          >
            <Outlet />
          </motion.div>
        </AnimatePresence>
      </div>
      <BottomTabBar />
    </>
  )
}
