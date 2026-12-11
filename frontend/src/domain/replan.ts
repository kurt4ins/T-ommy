import type { PlanDiff, PlanDiffItem, StepStatus } from '../api/types'
import { formatDate } from './format'

export interface ReplanView {
  changed: (PlanDiffItem & { beforeText: string | null; afterText: string | null })[]
  /** Finished steps: they stay whatever the person decides. */
  keptDone: { step_id: string; title: string }[]
  /** Steps that did not work out: they stay in the history. */
  keptFailed: { step_id: string; title: string }[]
  /** Steps that are still ahead or in progress and do not change. */
  keptOpen: { step_id: string; title: string; status: StepStatus }[]
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

function readable(value: string | null): string | null {
  if (value === null) return null
  return ISO_DATE.test(value) ? formatDate(value) : value
}

/** Splits the server's diff into what the screen shows: what changes, what is kept and already done, what is kept and ahead. */
export function viewReplan(diff: PlanDiff): ReplanView {
  const order: PlanDiffItem['kind'][] = ['removed', 'not_needed', 'replaced', 'moved', 'added']
  return {
    changed: [...diff.changed]
      .sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
      .map((item) => ({ ...item, beforeText: readable(item.before), afterText: readable(item.after) })),
    keptDone: diff.kept.filter((item) => item.status === 'done').map(({ step_id, title }) => ({ step_id, title })),
    keptFailed: diff.kept.filter((item) => item.status === 'failed').map(({ step_id, title }) => ({ step_id, title })),
    keptOpen: diff.kept.filter((item) => item.status !== 'done' && item.status !== 'failed'),
  }
}
