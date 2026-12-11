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

const DAY = 86_400_000

function parse(iso: string): number {
  return Date.parse(`${iso.slice(0, 10)}T00:00:00Z`)
}

export function addDays(iso: string, days: number): string {
  return new Date(parse(iso) + days * DAY).toISOString().slice(0, 10)
}

/** The Monday of the week that holds the date. */
export function mondayOf(iso: string): string {
  const day = new Date(parse(iso)).getUTCDay()
  return addDays(iso, -((day + 6) % 7))
}

export interface CalendarItem {
  stepId: string
  title: string
  hours: number
  /** A deadline of the step falls on this day. */
  deadline: boolean
}

/**
 * One week of the plan laid out by days, as the prototype's calendar does: every open step that runs this week
 * gets its share of hours (its hours spread evenly over its weeks), cut into pieces of at most a fifth of the
 * weekly time, and the pieces fill the days from Monday on, without going over the weekly time.
 * A deadline is shown on its own day even when no hours are left for it.
 */
export function weekSchedule(
  steps: Pick<PlanStep, 'id' | 'title' | 'status' | 'hours_planned' | 'week_start' | 'week_end' | 'deadline_on' | 'priority'>[],
  monday: string,
  capacity: number,
): CalendarItem[][] {
  const days: CalendarItem[][] = Array.from({ length: 7 }, () => [])
  const sunday = addDays(monday, 6)
  const running = steps
    .filter((step) => isOpen(step) && step.week_start <= monday && monday <= step.week_end)
    .sort((a, b) => b.priority - a.priority || a.week_start.localeCompare(b.week_start) || a.title.localeCompare(b.title, 'ru'))
  const piece = Math.max(1, Math.ceil(capacity / 5))
  let left = Math.max(0, capacity)
  let day = 0
  for (const step of running) {
    const weeks = Math.round((parse(step.week_end) - parse(step.week_start)) / (7 * DAY)) + 1
    let hours = Math.ceil(step.hours_planned / Math.max(1, weeks))
    while (hours > 0 && left > 0 && day < 7) {
      const scheduled = Math.min(hours, piece, left)
      days[day]!.push({ stepId: step.id, title: step.title, hours: scheduled, deadline: false })
      hours -= scheduled
      left -= scheduled
      day += 1
      if (day === 7 && left > 0) day = 0
      if (days.every((items) => items.reduce((sum, item) => sum + item.hours, 0) >= piece)) break
    }
  }
  for (const step of steps) {
    if (!isOpen(step) || !step.deadline_on || step.deadline_on < monday || step.deadline_on > sunday) continue
    const index = Math.round((parse(step.deadline_on) - parse(monday)) / DAY)
    const items = days[index]!
    const existing = items.find((item) => item.stepId === step.id)
    if (existing) existing.deadline = true
    else items.push({ stepId: step.id, title: step.title, hours: 0, deadline: true })
  }
  return days
}
