import { useEffect, useRef } from 'react'

import { type AnalyticsEvent, type AnalyticsProperties, track } from './analytics'

/** Sends the event once, when the screen it is put on is shown. Renders nothing. */
export function TrackView({ event, properties }: { event: AnalyticsEvent; properties: AnalyticsProperties }) {
  const sent = useRef(false)
  useEffect(() => {
    if (sent.current) return
    sent.current = true
    track(event, properties)
  }, [event, properties])
  return null
}
