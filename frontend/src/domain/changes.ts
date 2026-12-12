import type { ChangeOutcome, PlanChange } from '../api/types'
import { plural } from './format'

/** What an event led to, as the person reads it. */
export const outcomeLabels: Record<ChangeOutcome, string> = {
  proposed: 'Предложен новый маршрут',
  auto_applied: 'Маршрут обновлён сам',
  no_change: 'Маршрут не изменился',
  failed: 'Перестроить не получилось',
}

export const outcomeTones: Record<ChangeOutcome, 'info' | 'warning' | 'neutral'> = {
  proposed: 'info',
  auto_applied: 'info',
  no_change: 'neutral',
  failed: 'warning',
}

/** One more line under a change: what it means for the person right now. */
export function changeNote(change: PlanChange): string | null {
  if (change.outcome === 'failed') return 'Действует прежний маршрут. Можно попросить помощника изменить его в диалоге.'
  if (change.outcome === 'auto_applied') return 'Изменились только сроки, подтверждать ничего не нужно.'
  if (change.outcome === 'proposed' && change.version_status === 'proposed') return 'Новая версия ждёт твоего решения.'
  if (change.outcome === 'proposed' && change.version_status === 'accepted') return 'Ты принял эту версию.'
  if (change.outcome === 'proposed' && change.version_status) return 'Эта версия больше не действует.'
  return null
}

/** For the staff: what a hand-made event did to the plans it touched, in one line. */
export function outcomesSummary(outcomes: ChangeOutcome[]): string {
  if (outcomes.length === 0) return 'Событие обработано. Ни один принятый маршрут оно не затронуло.'
  const counts = new Map<ChangeOutcome, number>()
  for (const outcome of outcomes) counts.set(outcome, (counts.get(outcome) ?? 0) + 1)
  const parts = [...counts].map(([outcome, count]) => `${outcomeLabels[outcome].toLowerCase()} (${count})`)
  return `Затронуто ${outcomes.length} ${plural(outcomes.length, 'маршрут', 'маршрута', 'маршрутов')}: ${parts.join(', ')}.`
}
