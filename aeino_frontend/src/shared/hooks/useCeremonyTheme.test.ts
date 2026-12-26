import { renderHook, cleanup } from '@testing-library/react'
import { describe, it, expect, afterEach } from 'vitest'

import { useCeremonyTheme } from './useCeremonyTheme'

afterEach(() => {
  cleanup()
  document.documentElement.classList.remove('theme-festive', 'theme-somber')
})

function hasClass(cls: string) {
  return document.documentElement.classList.contains(cls)
}

describe('useCeremonyTheme', () => {
  it.each(['wedding', 'birthday', 'engagement', 'anniversary', 'baby_shower', 'celebration'])(
    'applies theme-festive and reports isFestive=true for %s',
    (code) => {
      const { result } = renderHook(() => useCeremonyTheme(code))

      expect(result.current.isFestive).toBe(true)
      expect(hasClass('theme-festive')).toBe(true)
      expect(hasClass('theme-somber')).toBe(false)
    }
  )

  it.each(['funeral', 'memorial', 'condolence'])(
    'applies theme-somber and reports isFestive=false for %s',
    (code) => {
      const { result } = renderHook(() => useCeremonyTheme(code))

      expect(result.current.isFestive).toBe(false)
      expect(hasClass('theme-somber')).toBe(true)
      expect(hasClass('theme-festive')).toBe(false)
    }
  )

  it('defaults to theme-somber when eventTypeCode is undefined', () => {
    const { result } = renderHook(() => useCeremonyTheme(undefined))

    expect(result.current.isFestive).toBe(false)
    expect(hasClass('theme-somber')).toBe(true)
  })

  it('defaults to theme-somber for an unrecognized code', () => {
    const { result } = renderHook(() => useCeremonyTheme('some_unknown_type'))

    expect(result.current.isFestive).toBe(false)
    expect(hasClass('theme-somber')).toBe(true)
  })

  it('switches classes when eventTypeCode changes from somber to festive', () => {
    const { result, rerender } = renderHook(({ code }) => useCeremonyTheme(code), {
      initialProps: { code: 'funeral' as string | undefined },
    })

    expect(result.current.isFestive).toBe(false)
    expect(hasClass('theme-somber')).toBe(true)

    rerender({ code: 'wedding' })

    expect(result.current.isFestive).toBe(true)
    expect(hasClass('theme-festive')).toBe(true)
    expect(hasClass('theme-somber')).toBe(false)
  })

  it('switches classes when eventTypeCode changes from festive to somber', () => {
    const { result, rerender } = renderHook(({ code }) => useCeremonyTheme(code), {
      initialProps: { code: 'wedding' as string | undefined },
    })

    expect(result.current.isFestive).toBe(true)
    expect(hasClass('theme-festive')).toBe(true)

    rerender({ code: 'funeral' })

    expect(result.current.isFestive).toBe(false)
    expect(hasClass('theme-somber')).toBe(true)
    expect(hasClass('theme-festive')).toBe(false)
  })

  it('removes both theme classes on unmount', () => {
    const { unmount } = renderHook(() => useCeremonyTheme('wedding'))

    expect(hasClass('theme-festive')).toBe(true)

    unmount()

    expect(hasClass('theme-festive')).toBe(false)
    expect(hasClass('theme-somber')).toBe(false)
  })

  it('never applies both theme classes simultaneously across a rerender', () => {
    const { rerender } = renderHook(({ code }) => useCeremonyTheme(code), {
      initialProps: { code: 'wedding' as string | undefined },
    })

    rerender({ code: 'funeral' })

    expect(hasClass('theme-festive') && hasClass('theme-somber')).toBe(false)
  })
})
