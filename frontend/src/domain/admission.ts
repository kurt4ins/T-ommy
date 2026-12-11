import type { AdmissionReason, AdmissionResult, BenefitState, FundingComparison, Funding } from '../api/types'
import { formatSigned, plural } from './format'
import { subjectLabel } from './labels'

const points = (count: number) => `${count} ${plural(count, 'балл', 'балла', 'баллов')}`

export const fundingPlace: Record<string, string> = { budget: 'на бюджет', paid: 'на платное' }

/** Where a score in the count came from. */
export const basisLabels: Record<string, string> = {
  final: 'итоговый',
  predicted: 'прогноз',
  trial: 'пробный',
  benefit: 'льгота за олимпиаду',
  what_if: 'сценарий',
}

const reasonTexts: Record<AdmissionReason, string> = {
  no_exam_rules: 'В каталоге нет правил приёма этой программы',
  missing_score: 'Не хватает балла по нужному предмету',
  minimum_unknown: 'Минимальный балл по предмету неизвестен',
  below_minimum: 'Не пройден минимум по предмету',
  below_passing: 'Сумма ниже проходного балла',
  passing_score_unknown: 'Проходной балл неизвестен',
}

export const benefitStateLabels: Record<BenefitState, string> = {
  applied: 'учтена',
  confirmation_score_missing: 'не учтена: нужен подтверждающий балл ЕГЭ',
  confirmation_score_low: 'не учтена: подтверждающий балл ЕГЭ ниже нужного',
  subject_not_required: 'не учтена: программа не требует этот предмет',
}

/** Problems of the count itself (a missing score, an unknown minimum), with the subjects named. */
export function problemTexts(result: AdmissionResult): string[] {
  return result.problems.map((problem) => {
    const subjects = problem.subjects.map((code) => subjectLabel(code).toLowerCase()).join(problem.choice_group ? ' или ' : ', ')
    return subjects ? `${reasonTexts[problem.reason]}: ${subjects}` : reasonTexts[problem.reason]
  })
}

/** "Проходной балл на бюджет в 2026 году: 297". The number never goes without its year. */
export function passingText(comparison: FundingComparison): string {
  const place = fundingPlace[comparison.funding] ?? comparison.funding
  if (comparison.passing_score === null) return `Проходной балл ${place} неизвестен`
  return `Проходной балл ${place} в ${comparison.passing_year} году: ${comparison.passing_score}`
}

export interface GapView {
  /** The difference in words. Null when there is nothing to compare: the screen shows the reasons instead. */
  text: string | null
  tone: 'success' | 'warning' | 'neutral'
  reasons: string[]
}

/**
 * The gap between the person's total and last year's passing score. No probabilities and no promises:
 * only the difference, and the reasons when it cannot be counted or the minimum is not passed.
 */
export function gapView(comparison: FundingComparison): GapView {
  if (comparison.verdict === 'without_exams') return { text: 'Поступление без экзаменов по диплому олимпиады', tone: 'success', reasons: [] }
  // An unknown passing score is already said by `passingText`; an unknown total by the problems above.
  if (comparison.gap === null) return { text: null, tone: 'neutral', reasons: [] }
  if (comparison.gap >= 0) {
    const minimumFailed = comparison.reasons.includes('below_minimum')
    return {
      text: comparison.gap === 0 ? 'Твоя сумма равна проходному баллу' : `Твоя сумма выше проходного на ${points(comparison.gap)}`,
      tone: minimumFailed ? 'warning' : 'success',
      reasons: minimumFailed ? ['Но не пройден минимум по предмету: сумма не поможет, пока он не пройден'] : [],
    }
  }
  return { text: `До проходного не хватает ${points(-comparison.gap)}`, tone: 'warning', reasons: [] }
}

/** Which kinds of place to show: paid only for a person who considers paid tuition. */
export function shownComparisons(result: AdmissionResult, paidTuition: boolean): FundingComparison[] {
  const wanted: Funding[] = paidTuition ? ['budget', 'paid'] : ['budget']
  return wanted.flatMap((funding) => result.comparisons.filter((comparison) => comparison.funding === funding))
}

/** "Условия 2028 года пока не подтверждены, расчёт по правилам 2026 года", or null when the rules are this year's. */
export function rulesNote(result: AdmissionResult): string | null {
  if (result.rules_confirmed || result.rules_year === null) return null
  return result.admission_year
    ? `Условия ${result.admission_year} года пока не подтверждены. Расчёт по правилам ${result.rules_year} года`
    : `Расчёт по правилам ${result.rules_year} года`
}

/** How a scenario moved the gap: "не хватало 55, не хватает 45 (+10)". Null when either side cannot be counted. */
export function gapChangeText(before: FundingComparison, after: FundingComparison): string | null {
  if (before.gap === null || after.gap === null) return null
  const say = (gap: number) => (gap >= 0 ? `запас ${points(gap)}` : `не хватает ${points(-gap)}`)
  return `Было: ${say(before.gap)}. Станет: ${say(after.gap)} (${formatSigned(after.gap - before.gap)})`
}

const INTERNAL = 'internal:'

/** How a subject of the count is named among the person's scores: the university's own exam is kept apart from the EGE. */
export function scoreKey(line: { subject: string; exam_kind: string }): string {
  return line.exam_kind === 'internal' ? INTERNAL + line.subject : line.subject
}

/** The reverse of `scoreKey`, for a scenario request. */
export function splitScoreKey(key: string): { subject: string; exam_kind: 'ege' | 'internal' } {
  return key.startsWith(INTERNAL) ? { subject: key.slice(INTERNAL.length), exam_kind: 'internal' } : { subject: key, exam_kind: 'ege' }
}

/** Subjects a scenario can shift: those the goal's programs count and the person has their own score for. */
export function shiftableSubjects(results: AdmissionResult[]): string[] {
  const subjects = new Set<string>()
  for (const result of results) for (const line of result.subjects) if (line.score !== null && line.basis !== 'benefit') subjects.add(scoreKey(line))
  return [...subjects]
}

/** Subjects the goal's programs ask for, the ones without a score first. */
export function requiredSubjects(results: AdmissionResult[]): string[] {
  const known = new Map<string, boolean>()
  for (const result of results) for (const line of result.subjects) known.set(scoreKey(line), (known.get(scoreKey(line)) ?? false) || line.score !== null)
  return [...known].sort((a, b) => Number(a[1]) - Number(b[1])).map(([subject]) => subject)
}
