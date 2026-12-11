import type { AgentStage, DiffKind, OpportunityKind, StepFeedback, StepStatus, Strategy } from '../api/types'

export const strategyLabels: Record<Strategy, string> = {
  exams: 'Через ЕГЭ',
  olympiads: 'Через олимпиады',
  combined: 'Комбинированный',
  custom: 'Короткий путь',
}

/** A status is never shown by colour alone: every one has words and an icon. */
export const statusLabels: Record<StepStatus, string> = {
  planned: 'Запланирован',
  in_progress: 'В работе',
  done: 'Сделан',
  failed: 'Не получилось',
  skipped: 'Пропущен',
  not_needed: 'Больше не нужен для цели',
}

export const feedbackLabels: Record<StepFeedback, string> = {
  easy: 'Легко',
  ok: 'Нормально',
  hard: 'Тяжело',
}

export const kindLabels: Record<OpportunityKind, string> = {
  olympiad: 'Олимпиада',
  course: 'Курс',
  internship: 'Стажировка',
  exam: 'Экзамен',
  event: 'Событие',
}

export function stepKindLabel(kind: string): string {
  if (kind in kindLabels) return kindLabels[kind as OpportunityKind]
  if (kind === 'project') return 'Проект'
  return 'Задача'
}

/** Stage names as the person sees them: what is happening, without percentages. */
export const stageLabels: Record<AgentStage, string> = {
  understand: 'Разбираемся в цели и профиле',
  search: 'Ищем возможности в каталоге',
  check: 'Проверяем требования и сроки',
  assemble: 'Собираем варианты маршрута',
  compare: 'Сравниваем стратегии',
  explain: 'Готовим объяснение',
}

export const stageOrder: AgentStage[] = ['understand', 'search', 'check', 'assemble', 'compare', 'explain']

export const diffLabels: Record<DiffKind, string> = {
  added: 'Новый шаг',
  removed: 'Шаг убран',
  moved: 'Срок изменился',
  replaced: 'Шаг заменён',
  not_needed: 'Больше не нужен для цели',
}
