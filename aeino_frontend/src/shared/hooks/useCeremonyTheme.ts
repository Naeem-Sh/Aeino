import { useEffect } from 'react'

const FESTIVE_CODES = new Set(['wedding', 'birthday', 'engagement', 'anniversary', 'baby_shower', 'celebration'])

export function useCeremonyTheme(eventTypeCode: string | undefined) {
  const isFestive = FESTIVE_CODES.has(eventTypeCode ?? '')

  useEffect(() => {
    const cls = isFestive ? 'theme-festive' : 'theme-somber'
    document.documentElement.classList.remove('theme-festive', 'theme-somber')
    document.documentElement.classList.add(cls)
    return () => {
      document.documentElement.classList.remove('theme-festive', 'theme-somber')
    }
  }, [isFestive])

  return { isFestive }
}
