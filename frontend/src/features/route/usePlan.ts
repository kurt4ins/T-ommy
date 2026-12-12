import { useMemo } from 'react'

import { useAcceptedVersion, useGoal } from '../../api/hooks'
import { buildRouteModel } from '../../domain/graph'

/** The goal, the accepted version and what the screens draw from it, in one place. */
export function usePlan() {
  const goal = useGoal()
  const accepted = useAcceptedVersion()
  const variants = goal.data?.variants
  const version = accepted.data
  const model = useMemo(() => (version && variants ? buildRouteModel(version, variants) : null), [version, variants])
  const failed = goal.isError ? goal : accepted.isError ? accepted : null
  return { goal, accepted, model, pending: goal.isPending || accepted.isPending, failed }
}
