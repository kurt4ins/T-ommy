import type { Opportunity, Track } from '../api/types'

export type Intent = 'university' | 'internship' | 'unknown'

/** Track and grade picked with one tap: "school-10", "spo-2". */
export type StudyValue = `${Track}-${number}`

export interface Study {
  track: Track
  grade: number
}

export const SCHOOL_GRADES = [8, 9, 10, 11] as const
export const SPO_YEARS = [1, 2, 3, 4] as const

export function studyValue(study: Study): StudyValue {
  return `${study.track}-${study.grade}`
}

export function parseStudy(value: string): Study | null {
  const match = /^(school|spo)-(\d{1,2})$/.exec(value)
  if (!match) return null
  const track = match[1] as Track
  const grade = Number(match[2])
  const allowed: readonly number[] = track === 'school' ? SCHOOL_GRADES : SPO_YEARS
  return allowed.includes(grade) ? { track, grade } : null
}

export function studyLabel({ track, grade }: Study): string {
  return track === 'school' ? `${grade} класс` : `${grade} курс колледжа`
}

/** A school student aims at a university, a college student at an internship: the goal screens support only these. */
export function goalIntent(track: Track): Exclude<Intent, 'unknown'> {
  return track === 'school' ? 'university' : 'internship'
}

export function intentLabel(intent: Intent): string {
  if (intent === 'university') return 'Поступление в вуз'
  if (intent === 'internship') return 'Стажировка или первая работа'
  return 'Цель пока не выбрана'
}

/** What the preview searches for: deadlines that matter for the goal. Empty means any kind. */
export function previewKinds(intent: Intent): Opportunity['kind'][] {
  if (intent === 'university') return ['olympiad', 'course', 'exam', 'event']
  if (intent === 'internship') return ['internship']
  return []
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

/** Hours a week said the way people think about them. */
export const HOURS = [
  { value: '4', label: '4 часа', hint: 'Около получаса в день' },
  { value: '6', label: '6 часов', hint: 'Около 50 минут в день' },
  { value: '8', label: '8 часов', hint: 'Чуть больше часа в день' },
  { value: '12', label: '12 часов', hint: 'Около двух часов по будням' },
  { value: '16', label: '16 и больше', hint: 'Подготовка в приоритете' },
] as const

export function hoursOption(hours: number): string | null {
  return HOURS.some((option) => option.value === String(hours)) ? String(hours) : null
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
