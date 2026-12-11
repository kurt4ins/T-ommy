import { useSyncExternalStore } from 'react'

/**
 * Whether the person has added the calendar link to their calendar app. The server cannot tell (a calendar
 * app reads the link without signing in), so the person marks it themselves and the mark is kept in this
 * browser, per account.
 *
 * - `new`: never opened the calendar panel. The icon shows a small "!".
 * - `seen`: opened it but did not mark it as added. A plain icon.
 * - `connected`: marked as added. A yellow icon with a check.
 */
export type SubscriptionState = 'new' | 'seen' | 'connected'

const key = (userId: string) => `tf.calendar-subscription.${userId}`

export function readSubscription(userId: string): SubscriptionState {
  const value = window.localStorage.getItem(key(userId))
  return value === 'seen' || value === 'connected' ? value : 'new'
}

const listeners = new Set<() => void>()

export function writeSubscription(userId: string, state: Exclude<SubscriptionState, 'new'>): void {
  window.localStorage.setItem(key(userId), state)
  for (const listener of listeners) listener()
}

/** For `useSyncExternalStore`: the top bar and the profile show the same mark. */
export function subscribeToMarks(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The link a calendar app subscribes to: the same address over the `webcal` scheme. */
export function webcalUrl(url: string): string {
  return url.replace(/^https?:\/\//, 'webcal://')
}

/** Google Calendar opens a subscription from its "add by URL" page. */
export function googleCalendarUrl(url: string): string {
  return `https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcalUrl(url))}`
}

/** The person's mark for the calendar, the same in every place that shows it. */
export function useCalendarMark(userId: string): [SubscriptionState, (state: 'seen' | 'connected') => void] {
  const state = useSyncExternalStore(subscribeToMarks, () => readSubscription(userId))
  return [state, (next) => writeSubscription(userId, next)]
}
