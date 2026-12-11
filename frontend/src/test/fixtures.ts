import type { GoalVariant, PlanStep, PlanVersion } from '../api/types'

export const variants: GoalVariant[] = [
  { id: 'v1', program_id: 'p1', opportunity_id: null, funding: 'budget', priority: 1, label: 'ВШЭ · ПМИ' },
  { id: 'v2', program_id: 'p2', opportunity_id: null, funding: 'budget', priority: 2, label: 'ИТМО · ПИ' },
  { id: 'v3', program_id: 'p3', opportunity_id: null, funding: 'budget', priority: 3, label: 'ИТМО · ИВТ' },
]

export function step(id: string, patch: Partial<PlanStep> = {}): PlanStep {
  return {
    id,
    opportunity_id: null,
    kind: 'course',
    title: `Шаг ${id}`,
    status: 'planned',
    week_start: '2027-01-04',
    week_end: '2027-01-11',
    deadline_on: null,
    hours_planned: 10,
    priority: 1,
    serves_variant_ids: ['v1'],
    result: null,
    result_score: null,
    result_comment: null,
    actual_hours: null,
    feedback: null,
    completed_at: null,
    ...patch,
  }
}

export function version(patch: Partial<PlanVersion> = {}): PlanVersion {
  return {
    id: 'ver-1',
    goal_id: 'goal-1',
    number: 1,
    strategy: 'exams',
    status: 'proposed',
    feasibility: 'confirmed',
    summary: null,
    metrics: { hours_per_week: 8, money: 0 },
    steps: [],
    edges: [],
    diff: null,
    based_on_number: null,
    ...patch,
  }
}
