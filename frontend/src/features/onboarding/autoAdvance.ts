import { useEffect, useRef } from 'react'

/** Long enough to see the tapped option light up, short enough not to wait for it. */
const ADVANCE_DELAY_MS = 180

/**
 * Moves on by itself after a tap or a click. A choice made with the arrow keys does not move on:
 * the arrows walk through the options, and "Дальше" confirms.
 */
export function useAutoAdvance<T>(advance: (value: T) => void) {
  const pointer = useRef(false)
  const timer = useRef<number | undefined>(undefined)
  const latest = useRef(advance)
  useEffect(() => {
    latest.current = advance
  })
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return {
    wrapperProps: { onPointerDown: () => (pointer.current = true), onKeyDown: () => (pointer.current = false) },
    chosen(value: T) {
      if (!pointer.current) return
      pointer.current = false
      window.clearTimeout(timer.current)
      timer.current = window.setTimeout(() => latest.current(value), ADVANCE_DELAY_MS)
    },
  }
}
