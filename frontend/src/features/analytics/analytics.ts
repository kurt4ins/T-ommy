import type { PostHog, PostHogConfig } from 'posthog-js'

import { backend } from '../../api'
import { api } from '../../api/client'

/**
 * Product analytics in PostHog, for the "conversion to action" funnel (see docs/analytics.md).
 *
 * It starts only for a signed-in person and only when the server gives a project key: without one,
 * and in the sample-data mode, nothing is loaded and nothing is sent. The person is known to PostHog
 * by the internal id alone. No autocapture of clicks and texts, no session recording, no surveys.
 * Events about the plan itself (a checked route, a rebuild, a marked step) go from the server,
 * which an ad blocker cannot stop.
 */

export type AnalyticsEvent = 'route_viewed' | 'action_started'
export type AnalyticsProperties = Record<string, string | number | boolean | null>

const OPTIONS: Partial<PostHogConfig> = {
  person_profiles: 'identified_only',
  persistence: 'localStorage',
  autocapture: false,
  capture_pageview: 'history_change',
  capture_pageleave: false,
  rageclick: false,
  capture_heatmaps: false,
  capture_dead_clicks: false,
  capture_exceptions: false,
  disable_session_recording: true,
  disable_surveys: true,
  disable_product_tours: true,
  disable_conversations: true,
  disable_external_dependency_loading: true,
  advanced_disable_flags: true,
  mask_all_text: true,
  mask_all_element_attributes: true,
}

/** Events that happened while the library was loading; sent once it is ready. */
const MAX_WAITING = 20

const state: {
  client: PostHog | null
  user: string | null
  loading: boolean
  waiting: [AnalyticsEvent, AnalyticsProperties][]
} = { client: null, user: null, loading: false, waiting: [] }

async function load(user: string): Promise<void> {
  const { data } = await api.GET('/api/analytics/config')
  if (!data?.posthog_key || !data.posthog_host) return
  const { default: posthog } = await import('posthog-js')
  if (state.user !== user) return
  posthog.init(data.posthog_key, { ...OPTIONS, api_host: data.posthog_host })
  posthog.identify(user)
  state.client = posthog
  for (const [event, properties] of state.waiting) posthog.capture(event, properties)
}

/** Called when the signed-in person is known. Safe to call again with the same id. */
export function startAnalytics(user: string): void {
  if (backend.mocked.accounts || state.user === user) return
  state.user = user
  if (state.client) {
    state.client.identify(user)
    return
  }
  if (state.loading) return
  state.loading = true
  load(user)
    .catch(() => {
      // Analytics never stands in the person's way: a blocked or failed load just sends nothing.
    })
    .finally(() => {
      state.loading = false
      state.waiting = []
    })
}

/** Called after signing out: the next person on this browser is not mixed up with this one. */
export function stopAnalytics(): void {
  state.user = null
  state.waiting = []
  state.client?.reset()
}

export function track(event: AnalyticsEvent, properties: AnalyticsProperties = {}): void {
  if (!state.user) return
  if (state.client) {
    state.client.capture(event, properties)
  } else if (state.loading && state.waiting.length < MAX_WAITING) {
    state.waiting.push([event, properties])
  }
}
