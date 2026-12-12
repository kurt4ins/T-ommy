import { useEffect } from 'react'

import { useMe } from '../../api/hooks'

import { startAnalytics, stopAnalytics } from './analytics'

/** Starts analytics for the signed-in person and stops it on signing out. Renders nothing. */
export function AnalyticsIdentity() {
  const me = useMe()
  const id = me.data?.id ?? null
  const signedOut = me.isSuccess && me.data === null
  useEffect(() => {
    if (id) startAnalytics(id)
    else if (signedOut) stopAnalytics()
  }, [id, signedOut])
  return null
}
