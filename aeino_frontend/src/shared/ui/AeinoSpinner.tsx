import { motion } from 'framer-motion'

interface Props {
  size?: 'sm' | 'md' | 'lg'
  className?: string
}

const sizes = { sm: 24, md: 36, lg: 52 }

export default function AeinoSpinner({ size = 'md', className = '' }: Props) {
  const px = sizes[size]
  return (
    <motion.div
      className={`flex items-center justify-center ${className}`}
      animate={{ rotate: 360 }}
      transition={{ duration: 1.2, repeat: Infinity, ease: 'linear' }}
      style={{ width: px, height: px }}
    >
      <div
        className="rounded-full border-2 border-transparent flex items-center justify-center font-black text-green-700"
        style={{
          width: px,
          height: px,
          fontSize: px * 0.45,
          borderTopColor: 'currentColor',
          borderRightColor: 'currentColor',
        }}
      >
        آ
      </div>
    </motion.div>
  )
}