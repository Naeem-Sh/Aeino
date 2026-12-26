import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MotionConfig } from 'framer-motion'
import { Toaster } from 'sonner'

import { AuthProvider, useAuthContext } from '@providers/AuthProvider'
import LandingPage from '@public/pages/LandingPage'
import LoginPage from '@public/pages/LoginPage'
import OtpPage from '@public/pages/OtpPage'
import JoinPage from '@public/pages/JoinPage'
import CeremonyPage from '@public/pages/CeremonyPage'
import GiftFormPage from '@public/pages/GiftFormPage'
import GiftResultPage from '@public/pages/GiftResultPage'
import PrivacyPolicyPage from '@public/pages/PrivacyPolicyPage'
import DashboardLayout from '@dashboard/layouts/DashboardLayout'
import DashboardPage from '@dashboard/pages/DashboardPage'
import ProfilePage from '@dashboard/pages/ProfilePage'
import CeremoniesPage from '@dashboard/pages/CeremoniesPage'
import CeremonyWizardPage from '@dashboard/pages/CeremonyWizardPage'
import CeremonyDetailPage from '@dashboard/pages/CeremonyDetailPage'
import GiftListPage from '@dashboard/pages/GiftListPage'
import InvitePage from '@dashboard/pages/InvitePage'
import InviteRecipientsPage from '@dashboard/pages/InviteRecipientsPage'
import InviteSendPage from '@dashboard/pages/InviteSendPage'
import SettlementsPage from '@dashboard/pages/SettlementsPage'
import MyGiftsPage from '@dashboard/pages/MyGiftsPage'
import WalletPage from '@dashboard/pages/WalletPage'
import InboxPage from '@dashboard/pages/InboxPage'
import GiftReceiptPage from '@dashboard/pages/GiftReceiptPage'
import ConsentModalGate from '@dashboard/components/ConsentModalGate'
import SupportWidget from '@shared/components/SupportWidget'
import SiteContentLoader from '@shared/content/SiteContentLoader'
import ContentEditOverlay from '@shared/content/ContentEditOverlay'
import ContentPreviewRouteSync from '@shared/content/ContentPreviewRouteSync'
import { isContentEditMode } from '@shared/content/previewMode'
import AppErrorBoundary from '@shared/components/AppErrorBoundary'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
    mutations: { retry: 0 },
  },
})

/**
 * @param allowContentPreview - opt this route into the Content Studio's framed
 *   preview, so an admin editing a page's copy sees the page instead of a
 *   redirect. Set only on the public pages the Studio lists; every dashboard
 *   route deliberately leaves it off. Requests still go out with whatever
 *   session the browser has, so this reveals no data a visitor could not fetch.
 */
function ProtectedRoute({
  children,
  allowContentPreview = false,
}: {
  children: React.ReactNode
  allowContentPreview?: boolean
}) {
  const { user, loading } = useAuthContext()
  if (allowContentPreview && isContentEditMode()) return <>{children}</>
  if (loading) return null
  if (!user) return <Navigate to="/" replace />
  return <>{children}</>
}

function GuestRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuthContext()
  // An operator previewing site copy is usually signed in as themselves; without
  // this, the landing/login/OTP pages they came to edit bounce to the dashboard.
  if (isContentEditMode()) return <>{children}</>
  if (loading) return null
  if (user) return <Navigate to="/dashboard" replace />
  return <>{children}</>
}

export default function App() {
  return (
    // reducedMotion="user" makes every motion.* component in the tree respect
    // the OS-level prefers-reduced-motion setting automatically — transform
    // and layout animations (rotate, scale, x/y slides) become instant while
    // color/opacity fades still run. Single shared switch, no per-component work.
    <MotionConfig reducedMotion="user">
      <AppErrorBoundary>
        <QueryClientProvider client={queryClient}>
          <SiteContentLoader />
          <BrowserRouter>
            {/* Inside the router on purpose: both re-run per navigation, which is
                what keeps the editor alive as the operator clicks through the
                framed page. */}
            <ContentPreviewRouteSync />
            <ContentEditOverlay />
            <AuthProvider>
              <Routes>
                {/* Public surfaces — instant navigation (no shared shell to preserve). */}
                <Route path="/" element={<GuestRoute><LandingPage /></GuestRoute>} />
                <Route path="/login" element={<GuestRoute><LoginPage /></GuestRoute>} />
                <Route path="/verify" element={<GuestRoute><OtpPage /></GuestRoute>} />
                <Route path="/join" element={<JoinPage />} />
                <Route path="/privacy-policy" element={<PrivacyPolicyPage />} />

                {/* Guest ceremony view: shared link / QR landing. OTP-first — the
                    page itself redirects unauthenticated guests through phone + OTP
                    and returns them here logged in, then shows the ceremony + a
                    همیاری CTA into the gift form below. */}
                <Route path="/ceremony/:code" element={<CeremonyPage />} />

                {/* Live gift flow — the per-person همیاری form. Reached from the
                    ceremony page's CTA; login-gated (guests are already logged in
                    by the OTP-first gate on CeremonyPage by the time they arrive). */}
                <Route
                  path="/gift/new/:code"
                  element={<ProtectedRoute allowContentPreview><GiftFormPage /></ProtectedRoute>}
                />
                <Route path="/gift/result" element={<GiftResultPage />} />
                <Route path="/gifts/receipt" element={<ProtectedRoute><GiftReceiptPage /></ProtectedRoute>} />

                {/* Ceremony wizard is a full-screen multi-step flow — intentionally
                    OUTSIDE the dashboard layout so the BottomTabBar doesn't compete
                    with the wizard's own step indicator + back arrow. */}
                <Route
                  path="/ceremonies/new"
                  element={<ProtectedRoute><CeremonyWizardPage /></ProtectedRoute>}
                />

                {/* Dashboard surfaces — wrapped in the persistent BottomTabBar shell.
                    The layout itself owns AnimatePresence around <Outlet/>, so the
                    bar stays mounted across in-tab navigations. */}
                <Route element={<ProtectedRoute><DashboardLayout /></ProtectedRoute>}>
                  <Route path="/dashboard" element={<DashboardPage />} />
                  <Route path="/profile" element={<ProfilePage />} />
                  <Route path="/ceremonies" element={<CeremoniesPage />} />
                  <Route path="/ceremonies/:id" element={<CeremonyDetailPage />} />
                  <Route path="/ceremonies/:id/gifts" element={<GiftListPage />} />
                  <Route path="/ceremonies/:id/invite" element={<InvitePage />} />
                  <Route
                    path="/ceremonies/:id/invite/recipients"
                    element={<InviteRecipientsPage />}
                  />
                  <Route path="/ceremonies/:id/invite/send" element={<InviteSendPage />} />
                  <Route path="/ceremonies/:id/settlements" element={<SettlementsPage />} />
                  <Route path="/gifts/my" element={<MyGiftsPage />} />
                  <Route path="/wallet" element={<WalletPage />} />
                  <Route path="/inbox" element={<InboxPage />} />
                </Route>

                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
              <ConsentModalGate />
              <SupportWidget />
              <Toaster position="top-center" richColors />
            </AuthProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </AppErrorBoundary>
    </MotionConfig>
  )
}
