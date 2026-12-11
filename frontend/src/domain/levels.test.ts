import { describe, expect, it } from 'vitest'

import type { GoalVariant, PlanStep } from '../api/types'
import { buildRouteModel } from './graph'
import { overviewGraph, stagesGraph } from './levels'

const step = (id: string, kind: string, extra: Partial<PlanStep> = {}) =>
  ({ id, title: id, kind, status: 'planned', hours_planned: 4, week_start: '2026-12-07', week_end: '2026-12-07', serves_variant_ids: ['v1'], priority: 0, ...extra }) as PlanStep
const variant = (id: string, priority: number) => ({ id, label: id, priority }) as GoalVariant

const version = {
  steps: [
    step('c1', 'course', { status: 'done' }),
    step('c2', 'course', { week_start: '2026-12-14', week_end: '2026-12-14' }),
    step('o1', 'olympiad', { week_start: '2027-01-11', week_end: '2027-01-11', serves_variant_ids: ['v1', 'v2'] }),
    step('e1', 'exam', { week_start: '2027-06-07', week_end: '2027-06-07' }),
  ],
  edges: [
    { from_step_id: 'c1', to_step_id: 'c2', reason: 'requirement' as const },
    { from_step_id: 'c2', to_step_id: 'o1', reason: 'requirement' as const },
    { from_step_id: 'c2', to_step_id: 'e1', reason: 'requirement' as const },
    { from_step_id: 'o1', to_step_id: 'e1', reason: 'next_stage' as const },
    { from_step_id: 'e1', to_step_id: 'c2', reason: 'requirement' as const },
  ],
}
const variants = [variant('v1', 1), variant('v2', 2)]
const model = buildRouteModel(version, variants)

describe('route projections', () => {
  it('groups steps by kind with progress and links groups only forward in time', () => {
    const graph = stagesGraph(model)
    expect(graph.nodes.map((node) => [node.title, node.done, node.total, node.hoursLeft])).toEqual([
      ['Курс', 1, 2, 4],
      ['Олимпиада', 0, 1, 4],
      ['Экзамен', 0, 1, 4],
    ])
    expect(graph.edges.map((edge) => `${edge.from}>${edge.to}`)).toEqual(['stage:course>stage:olympiad', 'stage:course>stage:exam', 'stage:olympiad>stage:exam'])
  })

  it('draws the goal, its kinds of work and the targets, the first target as the main one', () => {
    const graph = overviewGraph(model, 'Поступить', variants)
    expect(graph.nodes[0]).toMatchObject({ id: 'goal', total: 4, done: 1 })
    const targets = graph.nodes.filter((node) => node.role === 'target')
    expect(targets.map((node) => [node.head, node.total])).toEqual([
      ['Основная цель', 4],
      ['Альтернатива', 1],
    ])
    expect(graph.edges).toContainEqual({ from: 'stage:exam', to: 'target:v1', kind: 'membership' })
    expect(graph.edges).toContainEqual({ from: 'stage:olympiad', to: 'target:v2', kind: 'membership' })
  })
})
