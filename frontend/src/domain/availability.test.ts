import { describe, expect, it } from 'vitest'

import type { PlanStep, StepEdge } from '../api/types'
import { availableSteps, isBlocked } from './availability'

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
