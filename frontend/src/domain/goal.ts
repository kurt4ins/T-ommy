import type { Funding, Program } from '../api/types'

export const MAX_UNIVERSITIES = 4
export const MAX_PROGRAMS_PER_UNIVERSITY = 4

/** Programs of the goal in the order of preference. */
export type Selection = Program[]

export type ToggleResult = { ok: true; selection: Selection } | { ok: false; reason: string }

/** Adds or removes a program, keeping the limit: up to 4 universities with up to 4 programs in each. */
export function toggleProgram(selection: Selection, program: Program): ToggleResult {
  if (selection.some((item) => item.id === program.id)) {
    return { ok: true, selection: selection.filter((item) => item.id !== program.id) }
  }
  const sameUniversity = selection.filter((item) => item.organization_id === program.organization_id)
  if (sameUniversity.length >= MAX_PROGRAMS_PER_UNIVERSITY) {
    return { ok: false, reason: `В одном вузе можно выбрать до ${MAX_PROGRAMS_PER_UNIVERSITY} программ` }
  }
  const universities = new Set(selection.map((item) => item.organization_id))
  if (sameUniversity.length === 0 && universities.size >= MAX_UNIVERSITIES) {
    return { ok: false, reason: `В цели может быть до ${MAX_UNIVERSITIES} вузов. Убери один, чтобы добавить другой` }
  }
  return { ok: true, selection: [...selection, program] }
}

export function moveProgram(selection: Selection, index: number, delta: -1 | 1): Selection {
  const target = index + delta
  if (target < 0 || target >= selection.length) return selection
  const next = [...selection]
  const [item] = next.splice(index, 1)
  next.splice(target, 0, item!)
  return next
}

/**
 * The passing score of the latest known year, always with the year.
 * Null means there is no confirmed number: the screen says "unknown", never zero.
 */
export function latestPassingScore(program: Program, funding: Funding): { year: number; score: number } | null {
  const known = program.admission_stats
    .filter((stat) => stat.funding === funding && stat.passing_score !== null)
    .sort((a, b) => b.year - a.year)[0]
  return known ? { year: known.year, score: known.passing_score! } : null
}

export function passingScoreText(program: Program, funding: Funding): string {
  const stat = latestPassingScore(program, funding)
  const place = funding === 'budget' ? 'на бюджет' : 'на платное'
  if (!stat) return `Проходной балл ${place} неизвестен`
  const scale = program.max_total_score ? ` из ${program.max_total_score}` : ''
  return `Проходной балл ${place} в ${stat.year} году: ${stat.score}${scale}`
}
