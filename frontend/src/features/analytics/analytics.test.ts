import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const posthog = { init: vi.fn(), identify: vi.fn(), capture: vi.fn(), reset: vi.fn() }
const config = vi.fn()
const mocked = { accounts: false }

vi.mock('posthog-js', () => ({ default: posthog }))
vi.mock('../../api/client', () => ({ api: { GET: (path: string) => config(path) } }))
vi.mock('../../api', () => ({ backend: { mocked } }))

type Analytics = typeof import('./analytics')

async function fresh(): Promise<Analytics> {
  vi.resetModules()
  return import('./analytics')
}

/** Lets the dynamic import and the config request finish. */
const settle = () => new Promise((resolve) => setTimeout(resolve, 0))

beforeEach(() => {
  vi.clearAllMocks()
  mocked.accounts = false
  config.mockResolvedValue({ data: { posthog_key: 'phc_test', posthog_host: 'https://eu.i.posthog.com' } })
})

afterEach(() => vi.clearAllMocks())

describe('analytics', () => {
  it('starts for a signed-in person, known by the internal id alone, without recording or autocapture', async () => {
    const analytics = await fresh()

    analytics.startAnalytics('user-1')
    analytics.track('route_viewed', { screen: 'strategies' }) // while loading
    await settle()
    analytics.track('action_started', { kind: 'opened_source' })

    expect(config).toHaveBeenCalledWith('/api/analytics/config')
    const [key, options] = posthog.init.mock.calls[0] ?? []
    expect(key).toBe('phc_test')
    expect(options).toMatchObject({
      api_host: 'https://eu.i.posthog.com',
      autocapture: false,
      disable_session_recording: true,
      person_profiles: 'identified_only',
    })
    expect(posthog.identify).toHaveBeenCalledWith('user-1')
    expect(posthog.capture.mock.calls).toEqual([
      ['route_viewed', { screen: 'strategies' }],
      ['action_started', { kind: 'opened_source' }],
    ])
  })

  it('loads nothing and sends nothing when the server has no key', async () => {
    config.mockResolvedValue({ data: { posthog_key: null, posthog_host: null } })
    const analytics = await fresh()

    analytics.startAnalytics('user-1')
    analytics.track('route_viewed', { screen: 'route' })
    await settle()
    analytics.track('route_viewed', { screen: 'route' })

    expect(posthog.init).not.toHaveBeenCalled()
    expect(posthog.capture).not.toHaveBeenCalled()
  })

  it('does nothing on sample data', async () => {
    mocked.accounts = true
    const analytics = await fresh()

    analytics.startAnalytics('user-1')
    await settle()

    expect(config).not.toHaveBeenCalled()
  })

  it('a failed request for the settings does not reach the person', async () => {
    config.mockRejectedValue(new TypeError('Failed to fetch'))
    const analytics = await fresh()

    analytics.startAnalytics('user-1')
    await settle()
    analytics.track('route_viewed', { screen: 'route' })

    expect(posthog.capture).not.toHaveBeenCalled()
  })

  it('forgets the person on signing out and sends nothing until someone signs in', async () => {
    const analytics = await fresh()
    analytics.startAnalytics('user-1')
    await settle()

    analytics.stopAnalytics()
    analytics.track('route_viewed', { screen: 'route' })
    analytics.startAnalytics('user-2')
    analytics.track('route_viewed', { screen: 'strategies' })

    expect(posthog.reset).toHaveBeenCalledTimes(1)
    expect(posthog.identify.mock.calls).toEqual([['user-1'], ['user-2']])
    expect(posthog.capture.mock.calls).toEqual([['route_viewed', { screen: 'strategies' }]])
    expect(posthog.init).toHaveBeenCalledTimes(1)
  })
})
