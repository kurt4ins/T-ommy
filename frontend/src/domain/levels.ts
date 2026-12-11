import type { GoalVariant, PlanStep } from '../api/types'
import type { RouteModel } from './graph'
import { stepKindLabel } from './labels'

/** The three projections of the route from the prototype: directions, stages, single steps. */
export type GraphLevel = 'overview' | 'stages' | 'tasks'

export interface SummaryNode {
  id: string
  role: 'goal' | 'group' | 'target'
  /** The small line on top: "Цель", "Этап", "Основная цель", "Альтернатива". */
  head: string
  title: string
  /** The steps the card stands for. */
  stepIds: string[]
  done: number
  total: number
  hoursLeft: number
}

export interface SummaryEdge {
  from: string
  to: string
  /** `required`: steps of one group wait for steps of the other; `membership`: the group belongs to the goal. */
  kind: 'required' | 'membership'
}

export interface SummaryGraph {
  nodes: SummaryNode[]
  edges: SummaryEdge[]
}

const closed = (step: PlanStep) => step.status === 'done' || step.status === 'skipped' || step.status === 'not_needed'

function summary(id: string, role: SummaryNode['role'], head: string, title: string, steps: PlanStep[]): SummaryNode {
  return {
    id,
    role,
    head,
    title,
    stepIds: steps.map((step) => step.id),
    done: steps.filter((step) => step.status === 'done').length,
    total: steps.length,
    hoursLeft: steps.filter((step) => !closed(step)).reduce((sum, step) => sum + step.hours_planned, 0),
  }
}

/** Steps grouped by what they are (courses, olympiads, exams...), in the order they first start. */
function groups(model: RouteModel): Map<string, PlanStep[]> {
  const result = new Map<string, PlanStep[]>()
  const steps = [...model.nodes.map((node) => node.step)].sort((a, b) => a.week_start.localeCompare(b.week_start))
  for (const step of steps) result.set(step.kind, [...(result.get(step.kind) ?? []), step])
  return result
}

/**
 * "Этапы": one card per kind of work; an arrow where steps of one kind wait for steps of another.
 * A kind can wait for another and be waited for by it (a trial exam before a course, the final exam after it):
 * only the arrows from the kind that starts earlier to the one that starts later are kept, so the map reads left to right.
 */
export function stagesGraph(model: RouteModel): SummaryGraph {
  const byKind = groups(model)
  const kindOf = new Map(model.nodes.map((node) => [node.id, node.step.kind]))
  const order = new Map([...byKind.keys()].map((kind, index) => [kind, index]))
  const nodes = [...byKind.entries()].map(([kind, steps]) => summary(`stage:${kind}`, 'group', 'Этап', stepKindLabel(kind), steps))
  const seen = new Set<string>()
  const edges: SummaryEdge[] = []
  for (const edge of model.edges) {
    const from = kindOf.get(edge.from_step_id)
    const to = kindOf.get(edge.to_step_id)
    if (!from || !to || order.get(from)! >= order.get(to)!) continue
    const key = `${from}>${to}`
    if (seen.has(key)) continue
    seen.add(key)
    edges.push({ from: `stage:${from}`, to: `stage:${to}`, kind: 'required' })
  }
  return { nodes, edges }
}

/**
 * "Направления": the goal, the kinds of work that lead to it and the programs or the internship it aims at.
 * Each target hangs on the kind of work whose step for it ends last: that is where the way to it closes.
 */
export function overviewGraph(model: RouteModel, goalTitle: string, variants: GoalVariant[]): SummaryGraph {
  const byKind = groups(model)
  const all = model.nodes.map((node) => node.step)
  const nodes: SummaryNode[] = [summary('goal', 'goal', 'Цель', goalTitle, all)]
  const edges: SummaryEdge[] = []
  for (const [kind, steps] of byKind) {
    nodes.push(summary(`stage:${kind}`, 'group', 'Направление', stepKindLabel(kind), steps))
    edges.push({ from: 'goal', to: `stage:${kind}`, kind: 'membership' })
  }
  const ordered = [...variants].sort((a, b) => a.priority - b.priority)
  ordered.forEach((variant, index) => {
    const serving = all.filter((step) => step.serves_variant_ids.includes(variant.id))
    nodes.push(summary(`target:${variant.id}`, 'target', index === 0 ? 'Основная цель' : 'Альтернатива', variant.label, serving))
    const last = [...serving].sort((a, b) => b.week_end.localeCompare(a.week_end))[0]
    edges.push({ from: last ? `stage:${last.kind}` : 'goal', to: `target:${variant.id}`, kind: 'membership' })
  })
  return { nodes, edges }
}
