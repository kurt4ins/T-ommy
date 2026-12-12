import type { PlanMetrics, PlanOverload } from '../api/types'
import { skillLabel, skillLevelLabels } from './labels'

/** Skills the goal asks for that nothing open in the catalog gives, in words. */
export function skillGaps(metrics: PlanMetrics | null): string[] {
  const lines = (metrics?.uncovered ?? [])
    .filter((need) => need.kind === 'skill' && need.subject)
    .map((need) => {
      const level = need.level !== null ? skillLevelLabels[need.level] : undefined
      return `${skillLabel(need.subject!)}${level ? `, ${level}` : ''}`
    })
  return [...new Set(lines)]
}

/** Why the olympiads do not cover every program of the goal, one line per program. */
export function benefitGaps(metrics: PlanMetrics | null): string[] {
  return (metrics?.benefit_gaps ?? []).map((line) => line.trim()).filter(Boolean)
}

export interface OverloadView {
  capacity: number
  dropped: string[]
  /** The three ways out, in the order the screen offers them. */
  exits: { kind: PlanOverload['options'][number]; text: string }[]
}

const EXIT_ORDER: PlanOverload['options'] = ['add_hours', 'replace_step', 'remove_variant']

/** What was taken out of an overloaded plan and what the person can do instead. Null when the plan fits. */
export function overloadView(metrics: PlanMetrics | null): OverloadView | null {
  const overload = metrics?.overload
  if (!overload) return null
  const texts: Record<PlanOverload['options'][number], string> = {
    add_hours: overload.enough_hours_per_week ? `Добавить часы: хватит ${overload.enough_hours_per_week} в неделю` : 'Добавить часы в неделю',
    replace_step: 'Попросить помощника заменить шаг на более лёгкий',
    remove_variant: 'Убрать один из вариантов цели',
  }
  const offered = overload.options ?? EXIT_ORDER
  return {
    capacity: overload.capacity,
    dropped: overload.dropped ?? [],
    exits: EXIT_ORDER.filter((kind) => offered.includes(kind)).map((kind) => ({ kind, text: texts[kind] })),
  }
}

const factLine = (fact: { title: string; detail: string }) => `${fact.title}: ${fact.detail}`

/** The goal's own step did not work out: what the plan says about where else to apply. */
export function targetNotes(metrics: PlanMetrics | null): string[] {
  return (metrics?.unconfirmed_fact_details ?? []).filter((fact) => fact.kind === 'target').map((fact) => fact.detail.trim() || fact.title)
}

/** Facts that wait for confirmation, without the notes about a failed target: those are shown on their own. */
export function pendingFacts(metrics: PlanMetrics | null): string[] {
  const targets = new Set((metrics?.unconfirmed_fact_details ?? []).filter((fact) => fact.kind === 'target').map(factLine))
  return (metrics?.unconfirmed_facts ?? []).filter((fact) => !targets.has(fact))
}
