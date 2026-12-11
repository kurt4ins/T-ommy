import { describe, expect, it } from 'vitest'

import type { PlanStep, StepEdge } from '../api/types'
import { addDays, availableSteps, isBlocked, mondayOf, weekSchedule } from './calendar'

const step = (id: string, extra: Partial<PlanStep> = {}) =>
  ({ id, title: id, status: 'planned', hours_planned: 10, week_start: '2026-12-07', week_end: '2026-12-07', deadline_on: null, priority: 0, ...extra }) as PlanStep
const edge = (from: string, to: string) => ({ from_step_id: from, to_step_id: to, reason: 'requirement' }) as StepEdge

describe('what can be started now', () => {
  it('offers open steps whose steps before them are closed', () => {
    const steps = [step('a', { status: 'done' }), step('b'), step('c'), step('d', { status: 'skipped' })]
    const edges = [edge('a', 'b'), edge('b', 'c')]
    expect(availableSteps(steps, edges).map((item) => item.id)).toEqual(['b'])
    expect(isBlocked(steps[2]!, steps, edges)).toBe(true)
    expect(isBlocked(steps[1]!, steps, edges)).toBe(false)
  })
})

describe('the week by days', () => {
  it('finds the Monday of any day', () => {
    expect(mondayOf('2026-12-11')).toBe('2026-12-07')
    expect(mondayOf('2026-12-07')).toBe('2026-12-07')
    expect(mondayOf('2026-12-13')).toBe('2026-12-07')
    expect(addDays('2026-12-28', 7)).toBe('2027-01-04')
  })

  it('spreads the hours of running steps over the days without going over the weekly time', () => {
    const steps = [step('long', { hours_planned: 20, week_start: '2026-11-30', week_end: '2026-12-14' }), step('short', { hours_planned: 3 })]
    const days = weekSchedule(steps, '2026-12-07', 10)
    const total = days.flat().reduce((sum, item) => sum + item.hours, 0)
    expect(total).toBeLessThanOrEqual(10)
    expect(days.flat().filter((item) => item.stepId === 'long').reduce((sum, item) => sum + item.hours, 0)).toBe(7)
    expect(days[0]![0]!.hours).toBe(2)
  })

  it('leaves out steps of other weeks and closed steps, and marks deadlines on their day', () => {
    const steps = [step('later', { week_start: '2026-12-14', week_end: '2026-12-14' }), step('done', { status: 'done' }), step('olympiad', { hours_planned: 0, deadline_on: '2026-12-10' })]
    const days = weekSchedule(steps, '2026-12-07', 5)
    expect(days.flat().map((item) => item.stepId)).toEqual(['olympiad'])
    expect(days[3]).toEqual([{ stepId: 'olympiad', title: 'olympiad', hours: 0, deadline: true }])
  })
})
