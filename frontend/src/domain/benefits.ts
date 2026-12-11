import type { Achievement } from '../api/types'
import { plural } from './format'
import { subjectLabel } from './labels'

type Benefit = Achievement['benefits'][number]

/** The programs counted in a line: "в 3 программах", nothing for one program or none named. */
function programsNote(benefits: Benefit[]): string {
  const programs = new Set(benefits.map((benefit) => benefit.program_id).filter(Boolean)).size
  return programs > 1 ? ` · ${programs} ${plural(programs, 'программа', 'программы', 'программ')}` : ''
}

/**
 * The confirmation a group asks for, as its easiest case: no condition when any program gives the benefit
 * without a score, otherwise the lowest score that already counts somewhere.
 */
function confirmNote(benefits: Benefit[]): string {
  if (benefits.some((benefit) => !benefit.confirm_min_score)) return ''
  return `, ЕГЭ от ${Math.min(...benefits.map((benefit) => benefit.confirm_min_score!))}`
}

/**
 * What an achievement gives, one short line per kind of benefit. The same benefit at several programs
 * (they differ only in the confirming score) is one line with the lowest score and the number of programs.
 */
export function benefitLines(achievement: Pick<Achievement, 'benefits'>): string[] {
  const groups = new Map<string, Benefit[]>()
  for (const benefit of achievement.benefits) {
    const key = [benefit.type, benefit.subject ?? '', benefit.points ?? ''].join('|')
    groups.set(key, [...(groups.get(key) ?? []), benefit])
  }
  const lines: string[] = []
  for (const group of groups.values()) {
    const { type, subject, points } = group[0]!
    const tail = confirmNote(group) + programsNote(group)
    if (type === 'admission_without_exams') lines.push(`Без экзаменов${tail}`)
    else if (type === 'exam_100' && subject) lines.push(`100 баллов: ${subjectLabel(subject).toLowerCase()}${tail}`)
    else if (type === 'extra_points' && points) lines.push(`+${points} ${plural(points, 'балл', 'балла', 'баллов')} к поступлению${programsNote(group)}`)
  }
  return lines
}
