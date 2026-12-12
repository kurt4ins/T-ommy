import { beforeEach, describe, expect, it } from 'vitest'

import { googleCalendarUrl, readSubscription, webcalUrl, writeSubscription } from './subscription'

describe('calendar subscription mark', () => {
  beforeEach(() => window.localStorage.clear())

  it('is new until the person opens the panel, and kept per account', () => {
    expect(readSubscription('a')).toBe('new')
    writeSubscription('a', 'seen')
    expect(readSubscription('a')).toBe('seen')
    expect(readSubscription('b')).toBe('new')
    writeSubscription('a', 'connected')
    expect(readSubscription('a')).toBe('connected')
  })

  it('turns the link into a calendar subscription', () => {
    const url = 'https://t.example/api/accompaniment/calendar/abc/plan.ics'
    expect(webcalUrl(url)).toBe('webcal://t.example/api/accompaniment/calendar/abc/plan.ics')
    expect(googleCalendarUrl(url)).toBe('https://calendar.google.com/calendar/r?cid=webcal%3A%2F%2Ft.example%2Fapi%2Faccompaniment%2Fcalendar%2Fabc%2Fplan.ics')
  })
})
