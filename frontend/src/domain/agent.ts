import type { AgentRun, AgentStage } from '../api/types'
import { stageOrder } from './labels'

/** The run is waiting for its turn or working: the screen keeps asking about it. */
export function isActive(run: AgentRun | null | undefined): run is AgentRun {
  return run?.status === 'queued' || run?.status === 'running'
}

/** The run has ended without a result: its `message` says why in words for the person. */
export function isRefused(run: AgentRun | null | undefined): run is AgentRun {
  return run?.status === 'failed' || run?.status === 'limit_exceeded'
}

/** The stages a run of this kind always goes through, in order. A chat run chooses them by the message. */
export function stagesOf(trigger: AgentRun['trigger']): AgentStage[] {
  if (trigger === 'suggest_goals') return ['understand', 'search', 'check', 'explain']
  if (trigger === 'replan') return ['understand', 'check', 'explain']
  return stageOrder
}

const FALLBACK: Record<AgentRun['trigger'], string> = {
  build: 'Сейчас не удалось подготовить маршрут. Каталог и сохранённый план доступны',
  replan: 'Сейчас не удалось подготовить объяснение. Каталог и сохранённый план доступны',
  chat: 'Сейчас не удалось подготовить ответ. Каталог и сохранённый план доступны',
  suggest_goals: 'Сейчас не удалось подобрать цели. Каталог и лента доступны, цель можно выбрать самому',
}

/** What the person reads about a run that gave nothing: the server's words, or ours if it sent none. */
export function refusalText(run: AgentRun): string {
  const text = run.message?.trim() || FALLBACK[run.trigger]
  // The server's lines come without the final full stop, and the screens go on after them.
  return /[.!?…]$/.test(text) ? text : `${text}.`
}

/**
 * The agent's own "not now" (one run at a time, the day's limit, too few reactions, a goal the profile
 * does not fit): the person did nothing wrong and nothing is broken, so the screens show it as a note.
 */
export function isAgentNotNow(error: unknown): boolean {
  const code = (error as { code?: unknown } | null)?.code
  return code === 'agent_busy' || code === 'agent_run_limit' || code === 'not_enough_reactions' || isGoalUnreachable(error)
}

/** No route to the goal can be built with the person's answers: the server's words say what stands in the way. */
export function isGoalUnreachable(error: unknown): boolean {
  return (error as { code?: unknown } | null)?.code === 'goal_unreachable'
}
