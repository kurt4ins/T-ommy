import type { Opportunity, Track } from '../api/types'

/** The four goals the questionnaire offers. A college is entered only after the 9th grade. */
export type Intent = 'college' | 'university' | 'internship'

export const INTENTS: readonly Intent[] = ['college', 'university', 'internship']

/** Track and grade picked with one tap: "school-10", "spo-2". */
export type StudyValue = `${Track}-${number}`

export interface Study {
  track: Track
  grade: number
}

export const SCHOOL_GRADES = [8, 9, 10, 11] as const

/**
 * A college student is asked only whether this is the last year: the plan does not depend on the exact year.
 * The profile stores a number, so each answer has one.
 */
export const SPO_STAGES = [
  { value: 'studying', grade: 2, label: 'Не на выпускном курсе' },
  { value: 'final', grade: 4, label: 'На выпускном курсе' },
] as const
/** "Я уже окончил колледж": stored as the year after the last one. */
export const SPO_GRADUATE_GRADE = 5
const SPO_MAX_GRADE = 5

export type SpoStage = (typeof SPO_STAGES)[number]['value'] | 'graduate'

/** Which of the offered answers a stored college year means. */
export function spoStage(grade: number): SpoStage {
  if (grade >= SPO_GRADUATE_GRADE) return 'graduate'
  return grade >= 4 ? 'final' : 'studying'
}

export function studyValue(study: Study): StudyValue {
  return `${study.track}-${study.grade}`
}

export function parseStudy(value: string): Study | null {
  const match = /^(school|spo)-(\d{1,2})$/.exec(value)
  if (!match) return null
  const track = match[1] as Track
  const grade = Number(match[2])
  const allowed = track === 'school' ? (SCHOOL_GRADES as readonly number[]).includes(grade) : grade >= 1 && grade <= SPO_MAX_GRADE
  return allowed ? { track, grade } : null
}

export function studyLabel({ track, grade }: Study): string {
  if (track === 'school') return `${grade} класс`
  const stage = spoStage(grade)
  if (stage === 'graduate') return 'Колледж окончен'
  return stage === 'final' ? 'Выпускной курс колледжа' : 'Колледж, не выпускной курс'
}

/**
 * The goals offered for a study: a college after the 9th grade, a university after the 11th grade
 * or after a college, an internship from the 10th grade on.
 */
export function availableIntents({ track, grade }: Study): Intent[] {
  if (track === 'spo') return ['university', 'internship']
  return grade <= 9 ? ['college', 'university'] : ['university', 'internship']
}

/** The goal the goal screen opens with when the person has not said which one they want. */
export function goalIntent(track: Track): Exclude<Intent, 'college'> {
  return track === 'school' ? 'university' : 'internship'
}

export function intentOption(intent: Intent, track: Track): { label: string; hint: string } {
  if (intent === 'college') return { label: 'Поступить в колледж после 9 класса', hint: 'Покажем, что поможет выбрать направление и подготовиться' }
  if (intent === 'internship') return { label: 'Попасть на стажировку', hint: 'Покажем стажировки и сроки подачи заявок' }
  return track === 'spo'
    ? { label: 'Поступить в вуз после колледжа', hint: 'Покажем программы и что нужно для поступления' }
    : { label: 'Поступить в вуз после 11 класса', hint: 'Покажем программы и олимпиады, которые дают льготы' }
}

export function intentLabel(intent: Intent): string {
  if (intent === 'university') return 'Поступление в вуз'
  if (intent === 'internship') return 'Стажировка'
  return 'Поступление в колледж'
}

/** What the preview searches for: deadlines that matter for the goal. */
export function previewKinds(intent: Intent): Opportunity['kind'][] {
  if (intent === 'university') return ['olympiad', 'course', 'exam', 'event']
  if (intent === 'internship') return ['internship']
  return ['olympiad', 'course', 'event']
}

export const PREVIEW_DEADLINES = 4

/**
 * The nearest deadlines that have not passed yet, soonest first.
 * Records without a deadline or with a stale check say nothing about a date, so they are left out.
 */
export function nearestDeadlines(items: Opportunity[], today: string, count = PREVIEW_DEADLINES): Opportunity[] {
  return items
    .filter((item) => item.deadline_on !== null && item.deadline_on >= today && !item.is_stale)
    .sort((a, b) => a.deadline_on!.localeCompare(b.deadline_on!) || a.title.localeCompare(b.title, 'ru'))
    .slice(0, count)
}

/** Whole days from today to a calendar date, both "YYYY-MM-DD". */
export function daysUntil(date: string, today: string): number {
  return Math.round((Date.parse(date.slice(0, 10)) - Date.parse(today.slice(0, 10))) / 86_400_000)
}

export interface ProgramLike {
  id: string
  name: string
  organization_id: string
  organization_name: string
  is_active: boolean
}

export interface ProgramSummary<P extends ProgramLike> {
  /** One program from each of the first universities, so the sample shows the breadth of the catalog. */
  sample: P[]
  programs: number
  universities: number
}

export const PREVIEW_PROGRAMS = 4

export function summarizePrograms<P extends ProgramLike>(programs: P[], count = PREVIEW_PROGRAMS): ProgramSummary<P> {
  const active = programs.filter((program) => program.is_active)
  const firstPerUniversity = new Map<string, P>()
  for (const program of active) if (!firstPerUniversity.has(program.organization_id)) firstPerUniversity.set(program.organization_id, program)
  return { sample: [...firstPerUniversity.values()].slice(0, count), programs: active.length, universities: firstPerUniversity.size }
}

/**
 * Hours a week as ranges: people know their time roughly. `value` is what the profile stores,
 * a number inside the range, so the plan fits the time without counting on its top.
 */
export const HOURS = [
  { value: '2', min: 1, max: 3, label: '1–3 часа', hint: 'Пара занятий в неделю' },
  { value: '5', min: 4, max: 6, label: '4–6 часов', hint: 'Около 40 минут в день' },
  { value: '8', min: 7, max: 10, label: '7–10 часов', hint: 'Около часа в день' },
  { value: '12', min: 11, max: 15, label: '11–15 часов', hint: 'Полтора-два часа в день' },
  { value: '16', min: 16, max: Infinity, label: '16 часов и больше', hint: 'Подготовка в приоритете' },
] as const

/** "7–10 часов" for 8: the answer as the person gave it. */
export function hoursRangeLabel(hours: number): string | null {
  return HOURS.find((option) => option.min <= hours && hours <= option.max)?.label ?? null
}

/** The range a stored number of hours falls into. */
export function hoursOption(hours: number): string | null {
  return HOURS.find((option) => option.min <= hours && hours <= option.max)?.value ?? null
}

export const REGIONS = [
  'Москва',
  'Санкт-Петербург',
  'Московская область',
  'Республика Татарстан',
  'Новосибирская область',
  'Свердловская область',
  'Краснодарский край',
  'Нижегородская область',
] as const

export const MIN_REGION_LENGTH = 2

export function regionValid(region: string): boolean {
  return region.trim().length >= MIN_REGION_LENGTH
}
