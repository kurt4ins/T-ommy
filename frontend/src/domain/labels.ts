import type { AchievementResult, AgentStage, DiffKind, ExamScoreKind, OpportunityKind, StepFeedback, StepStatus, Strategy } from '../api/types'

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

/** A step the person prepares for on their own: no catalog record behind it, so no known hours and no deadline. */
export const EXAM_PREP = 'exam_prep'

export function stepKindLabel(kind: string): string {
  if (kind in kindLabels) return kindLabels[kind as OpportunityKind]
  if (kind === EXAM_PREP) return 'Самоподготовка'
  if (kind === 'project') return 'Проект'
  return 'Задача'
}

export const resultLabels: Record<AchievementResult, string> = {
  participant: 'Участник',
  prize_winner: 'Призёр',
  winner: 'Победитель',
}

/** Exam subjects of the catalog. The exam of a university itself comes as `internal:<code>`. */
const subjectNames: Record<string, string> = {
  math: 'Математика',
  informatics: 'Информатика',
  russian: 'Русский язык',
  physics: 'Физика',
  english: 'Английский язык',
  chemistry: 'Химия',
  biology: 'Биология',
  social: 'Обществознание',
  history: 'История',
  literature: 'Литература',
  geography: 'География',
}

export const subjectCodes = Object.keys(subjectNames)

const INTERNAL = 'internal:'

export function subjectLabel(code: string): string {
  if (code.startsWith(INTERNAL)) return `Испытание вуза: ${(subjectNames[code.slice(INTERNAL.length)] ?? code.slice(INTERNAL.length)).toLowerCase()}`
  return subjectNames[code] ?? code
}

export const examScoreKindLabels: Record<ExamScoreKind, string> = {
  trial: 'Пробный',
  predicted: 'Прогноз',
  final: 'Итоговый',
}

/** Skills of the catalog's closed list, as they are named for people. */
const skillNames: Record<string, string> = {
  programming: 'Программирование',
  python: 'Python',
  cpp: 'C++',
  java: 'Java',
  algorithms: 'Алгоритмы и структуры данных',
  olymp_informatics: 'Олимпиадная информатика',
  olymp_math: 'Олимпиадная математика',
  math: 'Математика',
  web: 'Веб-разработка',
  sql: 'Базы данных и SQL',
  data_analysis: 'Анализ данных',
  ml: 'Машинное обучение',
  git: 'Git',
  testing: 'Тестирование',
}

export function skillLabel(code: string): string {
  return skillNames[code] ?? code
}

export const skillLevelLabels = ['нет', 'начальный уровень', 'средний уровень', 'продвинутый уровень']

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
