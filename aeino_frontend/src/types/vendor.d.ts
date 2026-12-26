/// <reference types="vite/client" />
/// <reference types="vite-plugin-pwa/client" />

/**
 * Ambient declarations for packages with missing/incomplete dist files.
 * lucide-react is resolved via vite alias to src/lib/lucide-react.tsx (no declaration needed).
 * Replace sonner declaration once npm install succeeds on a network-connected machine.
 */

declare module 'sonner' {
  import type { FC } from 'react'

  type ToastTypes = 'normal' | 'action' | 'success' | 'error' | 'loading' | 'info' | 'warning'

  interface ToastOptions {
    description?: string
    duration?: number
    id?: string | number
  }

  interface ExternalToast extends ToastOptions {
    [key: string]: unknown
  }

  type ToastFunction = {
    (message: string, opts?: ExternalToast): string | number
    success(message: string, opts?: ExternalToast): string | number
    error(message: string, opts?: ExternalToast): string | number
    info(message: string, opts?: ExternalToast): string | number
    warning(message: string, opts?: ExternalToast): string | number
    loading(message: string, opts?: ExternalToast): string | number
    dismiss(id?: string | number): void
  }

  export const toast: ToastFunction

  export interface ToasterProps {
    position?: 'top-left' | 'top-center' | 'top-right' | 'bottom-left' | 'bottom-center' | 'bottom-right'
    richColors?: boolean
    expand?: boolean
    duration?: number
    gap?: number
    visibleToasts?: number
    closeButton?: boolean
    toastOptions?: ExternalToast
    className?: string
    style?: React.CSSProperties
    offset?: string | number
    theme?: 'light' | 'dark' | 'system'
  }

  export const Toaster: FC<ToasterProps>
}
