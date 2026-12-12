import { pendingFacts } from './caveats'
import type { GoalVariant, PlanVersion } from '../api/types'
import { buildRouteModel, sharedShare } from './graph'

export interface Deadline {
  step_id: string
  title: string
  date: string
}

export interface StrategySummary {
  version: PlanVersion
  /** Hours in the busiest week: this is the number strategies are compared by. */
  hoursPerWeek: number | null
  /** Hours in an average week, when the backend counted them. */
  hoursAverage: number | null
  /** Steps whose effort nobody knows: the hours above do not include them. */
  hoursUnknownSteps: number
  money: number | null
  /** Up to three deadlines that are still ahead, the nearest first. */
  nearestDeadlines: Deadline[]
  /** Risk in the agent's words. Null when it gave none: the screen says so instead of inventing one. */
  risk: string | null
  sharedShare: number
  sharedSteps: number
  totalSteps: number
  /** Hours a week above what the person has. Zero when the plan fits. */
  overloadHours: number
  conditional: boolean
  unconfirmedFacts: string[]
}

export interface Comparison {
  strategies: StrategySummary[]
  /** Version ids with the best value. Empty when all are equal or unknown: nothing to point out. */
  leastHours: string[]
  leastMoney: string[]
  mostShared: string[]
  /**
   * Whether the goal has several variants. With one variant no step can serve several of them,
   * so the share of shared steps is always zero and is not shown.
   */
  sharedMatters: boolean
}

export function summarizeStrategy(
  version: PlanVersion,
  variants: GoalVariant[],
  hoursAvailable: number | null,
  today: string,
): StrategySummary {
  const model = buildRouteModel(version, variants)
  const metrics = version.metrics
  const nearestDeadlines = model.nodes
    .filter((node) => node.step.deadline_on !== null && node.step.deadline_on >= today && node.step.status !== 'done')
    .map((node) => ({ step_id: node.id, title: node.step.title, date: node.step.deadline_on! }))
    .sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title, 'ru'))
    .slice(0, 3)
  const hoursPerWeek = metrics?.hours_per_week ?? null
  const unconfirmedFacts = pendingFacts(metrics)
  return {
    version,
    hoursPerWeek,
    hoursAverage: metrics?.hours_per_week_average ?? null,
    hoursUnknownSteps: model.nodes.filter((node) => node.hoursUnknown).length,
    money: metrics?.money ?? null,
    nearestDeadlines,
    risk: metrics?.risk?.trim() || null,
    // The server's number wins; without it the share is counted from the same steps the graph draws.
    sharedShare: metrics?.shared_step_share ?? sharedShare(model.nodes),
    sharedSteps: model.nodes.filter((node) => node.shared).length,
    totalSteps: model.nodes.length,
    overloadHours: hoursPerWeek !== null && hoursAvailable !== null ? Math.max(0, hoursPerWeek - hoursAvailable) : 0,
    conditional: version.feasibility === 'conditional' || (metrics?.unconfirmed_facts ?? []).length > 0,
    unconfirmedFacts,
  }
}

function best(strategies: StrategySummary[], value: (item: StrategySummary) => number | null, direction: 'min' | 'max'): string[] {
  const known = strategies.filter((item) => value(item) !== null)
  if (known.length < 2) return []
  const values = known.map((item) => value(item)!)
  const target = direction === 'min' ? Math.min(...values) : Math.max(...values)
  const winners = known.filter((item) => value(item) === target)
  return winners.length === known.length ? [] : winners.map((item) => item.version.id)
}

/** Puts the proposed strategies side by side. Order is the server's (version number). */
export function compareStrategies(
  versions: PlanVersion[],
  variants: GoalVariant[],
  hoursAvailable: number | null,
  today: string,
): Comparison {
  const strategies = [...versions]
    .sort((a, b) => a.number - b.number)
    .map((version) => summarizeStrategy(version, variants, hoursAvailable, today))
  return {
    strategies,
    leastHours: best(strategies, (item) => item.hoursPerWeek, 'min'),
    leastMoney: best(strategies, (item) => item.money, 'min'),
    mostShared: best(strategies, (item) => (item.totalSteps > 0 ? Math.round(item.sharedShare * 100) : null), 'max'),
    sharedMatters: variants.length > 1,
  }
}
