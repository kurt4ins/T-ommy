import type { PlanStep, StepEdge } from '../api/types'

/** Steps that still need doing. */
export function isOpen(step: Pick<PlanStep, 'status'>): boolean {
  return step.status === 'planned' || step.status === 'in_progress'
}

/** A step is closed for the steps after it when it is done or no longer needed. */
function isClosed(step: Pick<PlanStep, 'status'>): boolean {
  return step.status === 'done' || step.status === 'skipped' || step.status === 'not_needed'
}

/** Open steps whose every step before them is closed: what can be started now. */
export function availableSteps<S extends Pick<PlanStep, 'id' | 'status' | 'week_start' | 'priority' | 'title'>>(steps: S[], edges: StepEdge[]): S[] {
  const byId = new Map(steps.map((step) => [step.id, step]))
  return steps
    .filter((step) => isOpen(step) && edges.every((edge) => edge.to_step_id !== step.id || !byId.has(edge.from_step_id) || isClosed(byId.get(edge.from_step_id)!)))
    .sort((a, b) => a.week_start.localeCompare(b.week_start) || b.priority - a.priority || a.title.localeCompare(b.title, 'ru'))
}

/** True when the step waits for a step before it that is not closed yet. */
export function isBlocked(step: Pick<PlanStep, 'id'>, steps: Pick<PlanStep, 'id' | 'status'>[], edges: StepEdge[]): boolean {
  const byId = new Map(steps.map((item) => [item.id, item]))
  return edges.some((edge) => edge.to_step_id === step.id && byId.has(edge.from_step_id) && !isClosed(byId.get(edge.from_step_id)!))
}
