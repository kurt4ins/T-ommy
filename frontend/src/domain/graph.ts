import type { GoalVariant, PlanStep, PlanVersion, StepEdge } from '../api/types'

export interface RouteNode {
  id: string
  step: PlanStep
  /** Labels of the goal variants the step works for, in the order of preference. */
  serves: string[]
  /** Works for more than one variant: drawn once and highlighted. */
  shared: boolean
  /** Nobody knows how long the step takes: its zero hours are not a number to show. */
  hoursUnknown: boolean
}

export interface RouteModel {
  nodes: RouteNode[]
  edges: StepEdge[]
}

/**
 * Turns a plan version into what the graph and the list draw.
 *
 * The meaning comes from the server as is. The client only protects itself from data it cannot draw:
 * a step repeated in the list is drawn once, an edge that points to a missing step or to itself is dropped.
 */
export function buildRouteModel(
  version: Pick<PlanVersion, 'steps' | 'edges'> & Partial<Pick<PlanVersion, 'metrics'>>,
  variants: GoalVariant[],
): RouteModel {
  const labels = new Map(variants.map((variant) => [variant.id, variant]))
  const hoursUnknown = new Set(version.metrics?.hours_unknown ?? [])
  const seen = new Set<string>()
  const nodes: RouteNode[] = []
  for (const step of version.steps) {
    if (seen.has(step.id)) continue
    seen.add(step.id)
    const served = [...new Set(step.serves_variant_ids)]
      .map((id) => labels.get(id))
      .filter((variant): variant is GoalVariant => variant !== undefined)
      .sort((a, b) => a.priority - b.priority)
    nodes.push({ id: step.id, step, serves: served.map((variant) => variant.label), shared: served.length > 1, hoursUnknown: hoursUnknown.has(step.id) })
  }
  const edgeKeys = new Set<string>()
  const edges = version.edges.filter((edge) => {
    const key = `${edge.from_step_id}>${edge.to_step_id}`
    if (edge.from_step_id === edge.to_step_id || !seen.has(edge.from_step_id) || !seen.has(edge.to_step_id)) return false
    if (edgeKeys.has(key)) return false
    edgeKeys.add(key)
    return true
  })
  return { nodes, edges }
}

/**
 * Order for the list view: a step never comes before the steps it depends on;
 * among the steps that are free to go, the earlier week comes first, then the higher priority.
 * A cycle (which a valid plan never has) does not hang the screen: the rest is appended by date.
 */
export function orderForList(model: RouteModel): RouteNode[] {
  const byId = new Map(model.nodes.map((node) => [node.id, node]))
  const pending = new Map(model.nodes.map((node) => [node.id, 0]))
  const next = new Map<string, string[]>()
  for (const edge of model.edges) {
    pending.set(edge.to_step_id, (pending.get(edge.to_step_id) ?? 0) + 1)
    next.set(edge.from_step_id, [...(next.get(edge.from_step_id) ?? []), edge.to_step_id])
  }
  const compare = (a: RouteNode, b: RouteNode) =>
    a.step.week_start.localeCompare(b.step.week_start) ||
    b.step.priority - a.step.priority ||
    a.step.title.localeCompare(b.step.title, 'ru')

  const result: RouteNode[] = []
  let ready = model.nodes.filter((node) => pending.get(node.id) === 0).sort(compare)
  while (ready.length > 0) {
    const node = ready.shift()!
    result.push(node)
    for (const id of next.get(node.id) ?? []) {
      const left = (pending.get(id) ?? 0) - 1
      pending.set(id, left)
      if (left === 0) ready.push(byId.get(id)!)
    }
    ready = ready.sort(compare)
  }
  if (result.length < model.nodes.length) {
    const placed = new Set(result.map((node) => node.id))
    result.push(...model.nodes.filter((node) => !placed.has(node.id)).sort(compare))
  }
  return result
}

/** Share of the steps that work for more than one variant, 0..1. */
export function sharedShare(nodes: Pick<RouteNode, 'shared'>[]): number {
  if (nodes.length === 0) return 0
  return nodes.filter((node) => node.shared).length / nodes.length
}

export interface Progress {
  done: number
  total: number
}

/** Steps that are no longer needed do not count: they are neither done nor ahead. */
export function progressOf(steps: Pick<PlanStep, 'status'>[]): Progress {
  const relevant = steps.filter((step) => step.status !== 'not_needed')
  return { done: relevant.filter((step) => step.status === 'done').length, total: relevant.length }
}

/** Whom the step works for, in words: shown on the node, in the list and in the step card. */
export function servesText(serves: string[]): string | null {
  if (serves.length === 0) return null
  if (serves.length === 1) return `Для варианта: ${serves[0]}`
  // A variant label starts with the university; several programs of one university collapse into it.
  const places = [...new Set(serves.map((label) => label.split(' · ')[0]!))]
  return `Общий шаг для ${serves.length} вариантов: ${places.join(', ')}`
}

/**
 * When the step ends and how long it takes, in words.
 * A step without a deadline runs until the end of its last week. Own preparation has no dates of its own
 * and unknown hours are never shown as zero.
 */
export function stepTimingText(node: Pick<RouteNode, 'step' | 'hoursUnknown'>, formatDate: (iso: string) => string, formatHours: (hours: number) => string, lastDay: (week: string) => string): string {
  const { step } = node
  const when = step.deadline_on ? `Дедлайн ${formatDate(step.deadline_on)}` : step.kind === 'exam_prep' ? 'Без срока' : `До ${formatDate(lastDay(step.week_end))}`
  return `${when} · ${node.hoursUnknown ? 'время не оценено' : formatHours(step.hours_planned)}`
}
