import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { type Variants, AnimatePresence, motion } from 'framer-motion'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  Headphones,
  Loader2,
  MessageSquare,
  Send,
  ShieldCheck,
  Ticket,
  X,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'

import { publicApi } from '@api'
import { mapBackendError } from '@api/errors'
import { useAuthContext } from '@shared/auth/AuthProvider'
import CeremonyCodeInput from '@shared/ui/CeremonyCodeInput'
import OtpInput from '@shared/ui/OtpInput'
import { CEREMONY_CODE_RE, normalizeCeremonyCode } from '@shared/utils/ceremonyCode'
import { isValidIranianPhone, maskPhone } from '@shared/utils/phone'

// ── Types ────────────────────────────────────────────────────────────────────

type ChatMode = 'ticket' | 'chat'
type Step =
  | 'idle'
  | 'menu'
  | 'identity'
  | 'form'
  | 'success'
  | 'chat'
  // Report a ceremony: describe it → prove the phone → confirmation.
  | 'report_form'
  | 'report_otp'
  | 'report_success'

/** How long the report OTP stays valid, mirrored from `settings.otp_expiry_seconds`. */
const REPORT_OTP_SECONDS = 120
const REPORT_MIN_DESCRIPTION = 10

function formatCountdown(s: number): string {
  const m = Math.floor(s / 60)
  return `${m}:${String(s % 60).padStart(2, '0')}`
}

interface GuestIdentity {
  name: string
  phone: string
}

interface TicketSession {
  ticketId: number
  sessionToken: string | null
}

interface SupportMessage {
  id: number
  sender_type: 'user' | 'agent'
  sender_name: string
  content: string
  created_at: string
}

interface MessagesResponse {
  ticket_id: number
  subject: string
  status: string
  channel: string
  messages: SupportMessage[]
}

// Routes wrapped by DashboardLayout render a fixed BottomTabBar (see App.tsx) —
// the FAB needs extra bottom clearance there so it doesn't sit on top of it.
const DASHBOARD_PATHS = ['/dashboard', '/profile', '/ceremonies', '/gifts', '/wallet']

// ── Panel animation ──────────────────────────────────────────────────────────

const panelVariants: Variants = {
  hidden: { y: '100%', opacity: 0 },
  visible: {
    y: 0,
    opacity: 1,
    transition: { type: 'spring', damping: 28, stiffness: 380 },
  },
  exit: { y: '100%', opacity: 0, transition: { duration: 0.18 } },
}

const stepVariants: Variants = {
  hidden: { opacity: 0, x: -8 },
  visible: { opacity: 1, x: 0, transition: { duration: 0.14 } },
  exit: { opacity: 0, x: 8, transition: { duration: 0.1 } },
}

// ── Component ────────────────────────────────────────────────────────────────

export default function SupportWidget() {
  const { t } = useTranslation()
  const { user } = useAuthContext()
  const isLoggedIn = !!user
  const { pathname } = useLocation()
  const hasBottomTabBar = DASHBOARD_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`))

  // widget state
  const [step, setStep] = useState<Step>('idle')
  const [chatMode, setChatMode] = useState<ChatMode>('chat')

  // guest identity
  const [guest, setGuest] = useState<GuestIdentity>({ name: '', phone: '' })
  const [guestErrors, setGuestErrors] = useState({ name: '', phone: '' })

  // ticket/chat form
  const [subject, setSubject] = useState('')
  const [firstMessage, setFirstMessage] = useState('')
  const [formErrors, setFormErrors] = useState({ subject: '', message: '' })

  // chat session
  const [session, setSession] = useState<TicketSession | null>(null)
  const [chatInput, setChatInput] = useState('')
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // ceremony report
  const [reportCode, setReportCode] = useState('')
  const [reportDescription, setReportDescription] = useState('')
  const [reportPhone, setReportPhone] = useState('')
  const [reportErrors, setReportErrors] = useState({ code: '', description: '', phone: '' })
  const [reportOtp, setReportOtp] = useState('')
  // The number the code actually went to, as the server normalized it.
  const [reportOtpTarget, setReportOtpTarget] = useState('')
  const [reportRemaining, setReportRemaining] = useState(REPORT_OTP_SECONDS)

  useEffect(() => {
    if (step !== 'report_otp' || reportRemaining <= 0) return
    const id = setInterval(() => setReportRemaining((r) => (r > 0 ? r - 1 : 0)), 1000)
    return () => clearInterval(id)
  }, [step, reportRemaining])

  // ── Chat polling ───────────────────────────────────────────────────────────

  const { data: chatData } = useQuery<MessagesResponse>({
    queryKey: ['support', 'messages', session?.ticketId],
    queryFn: async () => {
      const params = session?.sessionToken ? `?session_token=${session.sessionToken}` : ''
      const res = await publicApi.get<MessagesResponse>(
        `/support/tickets/${session!.ticketId}/messages${params}`,
      )
      return res.data
    },
    enabled: step === 'chat' && !!session,
    refetchInterval: 4000,
    staleTime: 0,
  })

  useEffect(() => {
    if (chatData?.messages?.length) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [chatData?.messages?.length])

  // ── Mutations ──────────────────────────────────────────────────────────────

  const createTicket = useMutation({
    mutationFn: async (payload: {
      subject: string
      first_message: string
      channel: ChatMode
      guest_name?: string
      guest_phone?: string
    }) => {
      const res = await publicApi.post<{ ticket_id: number; session_token: string | null }>(
        '/support/tickets',
        payload,
      )
      return res.data
    },
    onSuccess: (data) => {
      setSession({ ticketId: data.ticket_id, sessionToken: data.session_token })
      setStep(chatMode === 'chat' ? 'chat' : 'success')
      setSubject('')
      setFirstMessage('')
    },
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  const sendMessage = useMutation({
    mutationFn: async (content: string) => {
      await publicApi.post(`/support/tickets/${session!.ticketId}/messages`, {
        content,
        ...(session?.sessionToken ? { session_token: session.sessionToken } : {}),
      })
    },
    onSuccess: () => setChatInput(''),
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  const requestReportOtp = useMutation({
    mutationFn: async (phone: string) => {
      const res = await publicApi.post<{ expires_in: number; phone: string }>(
        '/support/ceremony-reports/request-otp',
        { phone },
      )
      return res.data
    },
    onSuccess: (data) => {
      setReportOtpTarget(data.phone)
      setReportRemaining(data.expires_in || REPORT_OTP_SECONDS)
      setReportOtp('')
      setStep('report_otp')
    },
    onError: (err) => toast.error(mapBackendError(err, t)),
  })

  const submitReport = useMutation({
    mutationFn: async (otpCode: string) => {
      await publicApi.post('/support/ceremony-reports', {
        ceremony_code: normalizeCeremonyCode(reportCode),
        description: reportDescription.trim(),
        // Ignored by the server for a logged-in caller, which uses the
        // session's own number — sent anyway so one payload covers both.
        phone: reportPhone.trim(),
        otp_code: otpCode,
      })
    },
    onSuccess: () => {
      setStep('report_success')
      setReportCode('')
      setReportDescription('')
      setReportOtp('')
    },
    onError: (err) => {
      // A wrong or expired code leaves the reporter on this step with their
      // description intact — retyping it because of a typo'd digit would be
      // the fastest way to lose the report.
      setReportOtp('')
      toast.error(mapBackendError(err, t))
    },
  })

  // ── Handlers ───────────────────────────────────────────────────────────────

  function openMode(mode: ChatMode) {
    setChatMode(mode)
    setStep(isLoggedIn ? 'form' : 'identity')
  }

  function openReport() {
    setReportErrors({ code: '', description: '', phone: '' })
    // A logged-in reporter's number is not editable: the server sends the code
    // to the session's own phone regardless, so an editable field would only
    // promise something it cannot deliver.
    setReportPhone(isLoggedIn ? (user?.phone ?? '') : '')
    setStep('report_form')
  }

  function handleReportFormSubmit() {
    const errors = { code: '', description: '', phone: '' }
    if (!CEREMONY_CODE_RE.test(normalizeCeremonyCode(reportCode))) {
      errors.code = t('support.report.code_invalid')
    }
    if (reportDescription.trim().length < REPORT_MIN_DESCRIPTION) {
      errors.description = t('support.report.description_too_short', {
        min: REPORT_MIN_DESCRIPTION,
      })
    }
    if (!isLoggedIn && !isValidIranianPhone(reportPhone)) {
      errors.phone = t('support.identity.phone_invalid')
    }
    setReportErrors(errors)
    if (errors.code || errors.description || errors.phone) return

    requestReportOtp.mutate(reportPhone.trim())
  }

  function handleReportOtpSubmit(code: string) {
    if (code.length < 6 || submitReport.isPending) return
    submitReport.mutate(code)
  }

  function handleIdentitySubmit() {
    const errors = { name: '', phone: '' }
    if (!guest.name.trim()) errors.name = t('support.identity.name_required')
    if (!isValidIranianPhone(guest.phone)) errors.phone = t('support.identity.phone_invalid')
    setGuestErrors(errors)
    if (errors.name || errors.phone) return
    setStep('form')
  }

  function handleFormSubmit() {
    const errors = { subject: '', message: '' }
    if (chatMode === 'ticket' && !subject.trim()) errors.subject = t('support.form.subject_required')
    if (!firstMessage.trim()) errors.message = t('support.form.message_required')
    setFormErrors(errors)
    if (errors.subject || errors.message) return

    createTicket.mutate({
      subject: chatMode === 'chat' ? t('support.chat.default_subject') : subject.trim(),
      first_message: firstMessage.trim(),
      channel: chatMode,
      ...(!isLoggedIn ? { guest_name: guest.name.trim(), guest_phone: guest.phone.trim() } : {}),
    })
  }

  function handleSend() {
    if (!chatInput.trim() || sendMessage.isPending) return
    sendMessage.mutate(chatInput.trim())
  }

  function handleBack() {
    const prev: Record<Step, Step> = {
      idle: 'idle',
      menu: 'idle',
      identity: 'menu',
      form: isLoggedIn ? 'menu' : 'identity',
      success: 'idle',
      chat: 'idle',
      report_form: 'menu',
      report_otp: 'report_form',
      report_success: 'idle',
    }
    setStep(prev[step])
  }

  function handleClose() {
    setStep('idle')
  }

  useEffect(() => {
    if (step === 'idle') return
    document.body.style.overflow = 'hidden'
    function onKey(e: KeyboardEvent): void {
      if (e.key === 'Escape') handleClose()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = ''
      window.removeEventListener('keydown', onKey)
    }
  }, [step])

  // ── Step titles ────────────────────────────────────────────────────────────

  function stepTitle(): string {
    switch (step) {
      case 'menu': return t('support.panel.title')
      case 'identity': return t('support.identity.title')
      case 'form': return chatMode === 'chat' ? t('support.form.chat_title') : t('support.form.ticket_title')
      case 'success': return t('support.success.title')
      case 'chat': return t('support.chat.title')
      case 'report_form': return t('support.report.title')
      case 'report_otp': return t('support.report.otp_title')
      case 'report_success': return t('support.report.success_title')
      default: return ''
    }
  }

  // ── Render helpers ─────────────────────────────────────────────────────────

  function renderMenu() {
    return (
      <div className="flex flex-col gap-3 mt-2">
        <button
          onClick={() => openMode('chat')}
          className="flex items-center gap-4 rounded-2xl border border-gray-100 bg-gray-50 p-4 text-right transition-colors hover:bg-green-50 hover:border-green-200"
        >
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-green-100 text-green-700">
            <MessageSquare size={20} />
          </span>
          <div className="flex-1 text-right">
            <p className="text-sm font-semibold text-gray-900">{t('support.menu.chat_title')}</p>
            <p className="mt-0.5 text-xs text-gray-500">{t('support.menu.chat_desc')}</p>
          </div>
          <ChevronLeft size={16} className="shrink-0 text-gray-400" />
        </button>

        <button
          onClick={() => openMode('ticket')}
          className="flex items-center gap-4 rounded-2xl border border-gray-100 bg-gray-50 p-4 text-right transition-colors hover:bg-blue-50 hover:border-blue-200"
        >
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-100 text-blue-700">
            <Ticket size={20} />
          </span>
          <div className="flex-1 text-right">
            <p className="text-sm font-semibold text-gray-900">{t('support.menu.ticket_title')}</p>
            <p className="mt-0.5 text-xs text-gray-500">{t('support.menu.ticket_desc')}</p>
          </div>
          <ChevronLeft size={16} className="shrink-0 text-gray-400" />
        </button>

        {/* Reporting a ceremony is not a support conversation — it goes to the
            admin ceremony queue, not to an agent — so it reads as its own
            thing rather than a third flavour of ticket. */}
        <button
          onClick={openReport}
          className="flex items-center gap-4 rounded-2xl border border-gray-100 bg-gray-50 p-4 text-right transition-colors hover:bg-amber-50 hover:border-amber-200"
        >
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
            <AlertTriangle size={20} />
          </span>
          <div className="flex-1 text-right">
            <p className="text-sm font-semibold text-gray-900">{t('support.menu.report_title')}</p>
            <p className="mt-0.5 text-xs text-gray-500">{t('support.menu.report_desc')}</p>
          </div>
          <ChevronLeft size={16} className="shrink-0 text-gray-400" />
        </button>
      </div>
    )
  }

  function renderReportForm() {
    return (
      <div className="flex flex-col gap-4 mt-2">
        <p className="text-sm leading-relaxed text-gray-500">{t('support.report.intro')}</p>

        <div>
          <CeremonyCodeInput
            id="report-ceremony-code"
            value={reportCode}
            onChange={(e) => setReportCode(e.target.value.toUpperCase())}
            showHint={false}
          />
          {reportErrors.code && (
            <p className="mt-1 text-center text-xs text-red-500">{reportErrors.code}</p>
          )}
        </div>

        <div className="flex flex-col gap-1">
          <label
            htmlFor="report-description"
            className="text-sm font-medium text-gray-700"
          >
            {t('support.report.description_label')}
          </label>
          <textarea
            id="report-description"
            value={reportDescription}
            onChange={(e) => setReportDescription(e.target.value)}
            rows={4}
            maxLength={2000}
            placeholder={t('support.report.description_placeholder')}
            className="w-full resize-none rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-amber-500 focus:ring-1 focus:ring-amber-200"
          />
          {reportErrors.description && (
            <p className="text-xs text-red-500">{reportErrors.description}</p>
          )}
        </div>

        {isLoggedIn ? (
          <p className="rounded-xl bg-gray-50 px-3.5 py-2.5 text-xs text-gray-500">
            {t('support.report.otp_to_account_phone', { phone: maskPhone(reportPhone) })}
          </p>
        ) : (
          <div className="flex flex-col gap-1">
            <label htmlFor="report-phone" className="text-sm font-medium text-gray-700">
              {t('support.report.phone_label')}
            </label>
            <input
              id="report-phone"
              type="tel"
              dir="ltr"
              value={reportPhone}
              onChange={(e) => setReportPhone(e.target.value)}
              placeholder={t('support.identity.phone_placeholder')}
              className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-left text-sm outline-none transition focus:border-amber-500 focus:ring-1 focus:ring-amber-200"
            />
            {reportErrors.phone ? (
              <p className="text-xs text-red-500">{reportErrors.phone}</p>
            ) : (
              <p className="text-[11px] leading-relaxed text-gray-400">
                {t('support.report.phone_hint')}
              </p>
            )}
          </div>
        )}

        <button
          onClick={handleReportFormSubmit}
          disabled={requestReportOtp.isPending}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-amber-600 py-3 text-sm font-semibold text-white transition hover:bg-amber-700 disabled:opacity-50 active:scale-[0.98]"
        >
          {requestReportOtp.isPending && <Loader2 size={16} className="animate-spin" />}
          {t('support.report.send_otp')}
        </button>
      </div>
    )
  }

  function renderReportOtp() {
    return (
      <div className="flex flex-col gap-5 mt-2">
        <p className="text-sm leading-relaxed text-gray-500">
          {t('support.report.otp_intro', { phone: maskPhone(reportOtpTarget) })}
        </p>

        <OtpInput
          value={reportOtp}
          onChange={(v) => {
            setReportOtp(v)
            if (v.length === 6) handleReportOtpSubmit(v)
          }}
          disabled={submitReport.isPending}
        />

        <button
          onClick={() => handleReportOtpSubmit(reportOtp)}
          disabled={reportOtp.length < 6 || submitReport.isPending}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-amber-600 py-3 text-sm font-semibold text-white transition hover:bg-amber-700 disabled:opacity-50 active:scale-[0.98]"
        >
          {submitReport.isPending && <Loader2 size={16} className="animate-spin" />}
          {t('support.report.submit')}
        </button>

        {reportRemaining > 0 ? (
          <p className="text-center text-xs text-gray-400">
            {t('support.report.otp_countdown', { time: formatCountdown(reportRemaining) })}
          </p>
        ) : (
          <button
            onClick={() => requestReportOtp.mutate(reportPhone.trim())}
            disabled={requestReportOtp.isPending}
            className="text-center text-xs font-medium text-amber-700 transition hover:text-amber-800 disabled:opacity-50"
          >
            {t('support.report.otp_resend')}
          </button>
        )}
      </div>
    )
  }

  function renderReportSuccess() {
    return (
      <div className="flex flex-col items-center gap-5 py-8 text-center">
        <div className="flex h-16 w-16 items-center justify-center rounded-full bg-amber-100 text-amber-600">
          <ShieldCheck size={36} />
        </div>
        <div>
          <p className="text-base font-bold text-gray-900">{t('support.report.success_title')}</p>
          <p className="mt-1 text-sm leading-relaxed text-gray-500">
            {t('support.report.success_desc')}
          </p>
        </div>
        <button
          onClick={handleClose}
          className="rounded-xl border border-gray-200 px-6 py-2.5 text-sm font-medium text-gray-700 transition hover:bg-gray-50"
        >
          {t('buttons.close')}
        </button>
      </div>
    )
  }

  function renderIdentity() {
    return (
      <div className="flex flex-col gap-4 mt-2">
        <p className="text-sm text-gray-500">{t('support.identity.intro')}</p>

        <div className="flex flex-col gap-1">
          <input
            type="text"
            value={guest.name}
            onChange={(e) => setGuest((g) => ({ ...g, name: e.target.value }))}
            placeholder={t('support.identity.name_placeholder')}
            className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-green-500 focus:ring-1 focus:ring-green-200"
          />
          {guestErrors.name && <p className="text-xs text-red-500">{guestErrors.name}</p>}
        </div>

        <div className="flex flex-col gap-1">
          <input
            type="tel"
            dir="ltr"
            value={guest.phone}
            onChange={(e) => setGuest((g) => ({ ...g, phone: e.target.value }))}
            placeholder={t('support.identity.phone_placeholder')}
            className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-left text-sm outline-none transition focus:border-green-500 focus:ring-1 focus:ring-green-200"
          />
          {guestErrors.phone && <p className="text-xs text-red-500">{guestErrors.phone}</p>}
        </div>

        <button
          onClick={handleIdentitySubmit}
          className="w-full rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 active:scale-[0.98]"
        >
          {t('buttons.next')}
        </button>
      </div>
    )
  }

  function renderForm() {
    return (
      <div className="flex flex-col gap-4 mt-2">
        {chatMode === 'ticket' && (
          <div className="flex flex-col gap-1">
            <input
              type="text"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              placeholder={t('support.form.subject_placeholder')}
              className="w-full rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-green-500 focus:ring-1 focus:ring-green-200"
            />
            {formErrors.subject && <p className="text-xs text-red-500">{formErrors.subject}</p>}
          </div>
        )}

        <div className="flex flex-col gap-1">
          <textarea
            value={firstMessage}
            onChange={(e) => setFirstMessage(e.target.value)}
            rows={chatMode === 'ticket' ? 4 : 5}
            placeholder={
              chatMode === 'chat'
                ? t('support.form.chat_placeholder')
                : t('support.form.message_placeholder')
            }
            className="w-full resize-none rounded-xl border border-gray-200 px-3.5 py-2.5 text-sm outline-none transition focus:border-green-500 focus:ring-1 focus:ring-green-200"
          />
          {formErrors.message && <p className="text-xs text-red-500">{formErrors.message}</p>}
        </div>

        <button
          onClick={handleFormSubmit}
          disabled={createTicket.isPending}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-green-600 py-3 text-sm font-semibold text-white transition hover:bg-green-700 disabled:opacity-50 active:scale-[0.98]"
        >
          {createTicket.isPending && <Loader2 size={16} className="animate-spin" />}
          {chatMode === 'chat' ? t('support.form.start_chat') : t('support.form.submit_ticket')}
        </button>
      </div>
    )
  }

  function renderSuccess() {
    return (
      <div className="flex flex-col items-center gap-5 py-8 text-center">
        <div className="flex h-16 w-16 items-center justify-center rounded-full bg-green-100 text-green-600">
          <CheckCircle2 size={36} />
        </div>
        <div>
          <p className="text-base font-bold text-gray-900">{t('support.success.title')}</p>
          <p className="mt-1 text-sm text-gray-500">{t('support.success.desc')}</p>
        </div>
        <button
          onClick={handleClose}
          className="rounded-xl border border-gray-200 px-6 py-2.5 text-sm font-medium text-gray-700 transition hover:bg-gray-50"
        >
          {t('buttons.close')}
        </button>
      </div>
    )
  }

  function renderChat() {
    const messages = chatData?.messages ?? []
    const isClosed = chatData?.status === 'closed'

    return (
      <div className="flex flex-col" style={{ height: 340 }}>
        {/* Message thread */}
        <div className="flex-1 overflow-y-auto space-y-3 py-2 px-0.5">
          {messages.length === 0 && (
            <p className="pt-6 text-center text-xs text-gray-400">{t('support.chat.empty')}</p>
          )}
          {messages.map((msg) => {
            const isUser = msg.sender_type === 'user'
            return (
              <div key={msg.id} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                <div
                  className={`max-w-[82%] rounded-2xl px-3.5 py-2 text-sm leading-relaxed ${
                    isUser
                      ? 'rounded-tr-sm bg-green-600 text-white'
                      : 'rounded-tl-sm bg-gray-100 text-gray-800'
                  }`}
                >
                  {!isUser && (
                    <p className="mb-0.5 text-[10px] font-semibold text-gray-400">
                      {msg.sender_name}
                    </p>
                  )}
                  <p style={{ direction: 'rtl' }}>{msg.content}</p>
                </div>
              </div>
            )
          })}
          <div ref={messagesEndRef} />
        </div>

        {/* Chat input */}
        {isClosed ? (
          <p className="border-t pt-3 text-center text-xs text-gray-400">
            {t('support.chat.closed')}
          </p>
        ) : (
          <div className="flex gap-2 border-t pt-3">
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  handleSend()
                }
              }}
              placeholder={t('support.chat.input_placeholder')}
              className="flex-1 rounded-xl border border-gray-200 px-3.5 py-2 text-sm outline-none transition focus:border-green-500 focus:ring-1 focus:ring-green-200"
            />
            <button
              onClick={handleSend}
              disabled={!chatInput.trim() || sendMessage.isPending}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-green-600 text-white transition hover:bg-green-700 disabled:opacity-40"
              aria-label={t('support.chat.send')}
            >
              {sendMessage.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Send size={15} />
              )}
            </button>
          </div>
        )}
      </div>
    )
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <>
      {/* Floating action button */}
      <AnimatePresence>
        {step === 'idle' && (
          <motion.button
            key="fab"
            initial={{ scale: 0, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0, opacity: 0 }}
            transition={{ type: 'spring', damping: 20, stiffness: 300 }}
            whileTap={{ scale: 0.93 }}
            onClick={() => setStep('menu')}
            className={`fixed ${hasBottomTabBar ? 'bottom-20' : 'bottom-6'} right-4 z-50 flex h-14 w-14 items-center justify-center rounded-full bg-green-600 text-white shadow-lg shadow-green-600/30 transition-colors hover:bg-green-700`}
            aria-label={t('support.panel.title')}
          >
            <Headphones size={24} />
          </motion.button>
        )}
      </AnimatePresence>

      {/* Panel + backdrop */}
      <AnimatePresence>
        {step !== 'idle' && (
          <>
            <motion.div
              key="backdrop"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed inset-0 z-40 bg-black/20 backdrop-blur-[2px]"
              onClick={handleClose}
            />

            <motion.div
              key="panel"
              role="dialog"
              aria-modal="true"
              aria-labelledby="support-panel-title"
              variants={panelVariants}
              initial="hidden"
              animate="visible"
              exit="exit"
              className={[
                // mobile: full-width bottom sheet
                'fixed bottom-0 left-0 right-0 z-50',
                'rounded-t-3xl bg-white shadow-2xl',
                'max-h-[88svh] overflow-hidden',
                // desktop: floating card pinned bottom-right
                'sm:bottom-6 sm:right-4 sm:left-auto',
                'sm:w-80 sm:rounded-3xl sm:max-h-[600px]',
              ].join(' ')}
              // Mobile sheet is flush to bottom-0 — inset it above the iPhone
              // home indicator so the last row is never tucked under it. Zero on
              // devices without a safe area and on the desktop floating card.
              style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
            >
              {/* Drag handle (mobile visual only) */}
              <div className="flex justify-center pt-3 pb-0 sm:hidden">
                <div className="h-1 w-10 rounded-full bg-gray-200" />
              </div>

              {/* Header */}
              <div className="flex items-center justify-between px-5 pt-4 pb-2">
                <div className="flex items-center gap-1.5">
                  {step !== 'menu' && step !== 'success' && step !== 'report_success' && (
                    <button
                      onClick={handleBack}
                      className="text-gray-400 transition hover:text-gray-600"
                      aria-label={t('buttons.back')}
                    >
                      <ChevronLeft size={20} />
                    </button>
                  )}
                  <span id="support-panel-title" className="text-base font-bold text-gray-900">{stepTitle()}</span>
                </div>
                <button
                  onClick={handleClose}
                  className="text-gray-400 transition hover:text-gray-600"
                  aria-label={t('buttons.cancel')}
                >
                  <X size={20} />
                </button>
              </div>

              {/* Body — animated step transitions */}
              <div
                className={`px-5 pb-safe-bottom pb-6 overflow-y-auto ${step === 'chat' ? '' : 'overflow-visible'}`}
              >
                <AnimatePresence mode="wait">
                  <motion.div
                    key={step}
                    variants={stepVariants}
                    initial="hidden"
                    animate="visible"
                    exit="exit"
                  >
                    {step === 'menu' && renderMenu()}
                    {step === 'identity' && renderIdentity()}
                    {step === 'form' && renderForm()}
                    {step === 'success' && renderSuccess()}
                    {step === 'chat' && renderChat()}
                    {step === 'report_form' && renderReportForm()}
                    {step === 'report_otp' && renderReportOtp()}
                    {step === 'report_success' && renderReportSuccess()}
                  </motion.div>
                </AnimatePresence>
              </div>
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </>
  )
}
