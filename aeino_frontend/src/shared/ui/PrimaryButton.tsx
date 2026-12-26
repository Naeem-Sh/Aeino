import { motion } from 'framer-motion'
import { Loader2 } from 'lucide-react'
import { type ReactNode } from 'react'

interface Props {
  children: ReactNode
  onClick?: () => void
  type?: 'button' | 'submit'
  loading?: boolean
  disabled?: boolean
  variant?: 'primary' | 'secondary' | 'ghost'
  fullWidth?: boolean
  className?: string
}

export default function PrimaryButton({
  children,
  onClick,
  type = 'button',
  loading,
  disabled,
  variant = 'primary',
  fullWidth = true,
  className = '',
}: Props) {
  const base =
    'flex items-center justify-center gap-2 font-bold rounded-2xl py-3.5 transition-colors shadow-sm'
  const variantStyles: Record<NonNullable<Props['variant']>, string> = {
    primary: 'bg-[var(--theme-cta-bg,#15803d)] text-[var(--theme-cta-text,#fff)]',
    secondary: 'bg-white text-gray-900 border border-gray-200',
    ghost: 'bg-transparent text-gray-600',
  }

  return (
    <motion.button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      whileTap={{ scale: 0.97 }}
      whileHover={{ scale: 1.01 }}
      className={`${base} ${variantStyles[variant]} ${fullWidth ? 'w-full' : ''} disabled:opacity-40 disabled:cursor-not-allowed ${className}`}
    >
      {loading ? <Loader2 size={18} className="animate-spin" /> : children}
    </motion.button>
  )
}