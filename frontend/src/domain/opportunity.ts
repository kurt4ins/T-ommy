import type { Opportunity, Outcome } from '../api/types'
import { plural } from './format'
import { skillLabel, skillLevelLabels, subjectLabel } from './labels'

const conditionPrefix: Record<NonNullable<Outcome['condition']>, string> = {
  participation: '',
  prize_winner: 'Призёрам и победителям: ',
  winner: 'Победителям: ',
}

function outcomeText(outcome: Outcome): string | null {
  switch (outcome.type) {
    case 'admission_without_exams':
      return 'поступление без экзаменов'
    case 'exam_100':
      return outcome.subject ? `100 баллов по предмету «${subjectLabel(outcome.subject).toLowerCase()}»` : '100 баллов по предмету'
    case 'extra_points':
      return outcome.points ? `дополнительные баллы при поступлении: ${outcome.points}` : 'дополнительные баллы при поступлении'
    case 'skill':
      if (!outcome.skill_code) return null
      return `навык «${skillLabel(outcome.skill_code)}»${outcome.level ? `, ${skillLevelLabels[outcome.level] ?? ''}` : ''}`
    case 'certificate':
      return 'сертификат'
    case 'portfolio':
      return 'строка в портфолио'
    case 'next_stage':
      return 'приглашение на следующий этап'
    default:
      return null
  }
}

/** What the screen knows about programs when it explains a benefit: names, and which ones are in the person's goal. */
export interface ProgramContext {
  names: ReadonlyMap<string, string>
  /** Programs of the person's goal. Benefits for them are named first. */
  mine?: ReadonlySet<string>
}

function confirmText(outcome: Outcome): string {
  if (!outcome.confirm_min_score) return ''
  // For a benefit tied to a program the subject is the exam that confirms it.
  const subject = outcome.program_id && outcome.subject ? ` по предмету «${subjectLabel(outcome.subject).toLowerCase()}»` : ''
  return ` (нужно подтвердить баллом ЕГЭ${subject} от ${outcome.confirm_min_score})`
}

/** "на программу «А»", "на программы «А», «Б» и ещё 2": the goal's programs by name, the rest counted. */
function programsText(ids: string[], context: ProgramContext | undefined): string {
  const named = ids.filter((id) => context?.names.has(id) && (!context.mine || context.mine.has(id)))
  const shown = (context?.mine ? named : named.slice(0, 4)).map((id) => `«${context!.names.get(id)}»`)
  const rest = ids.length - shown.length
  if (shown.length === 0) return `на ${ids.length} ${plural(ids.length, 'программу', 'программы', 'программ')}`
  const head = `на ${shown.length === 1 ? 'программу' : 'программы'} ${shown.join(', ')}`
  return rest > 0 ? `${head} и ещё ${rest}` : head
}

/**
 * What an opportunity gives, in words, from the catalog's single format.
 * Outcomes with the same condition go into one line; the condition (who gets it) is said first.
 * A benefit that needs a confirming exam score says so: it is not unconditional.
 * A benefit that works only for certain programs gets a line of its own that names them.
 */
export function outcomeLines(opportunity: Pick<Opportunity, 'outcomes'>, context?: ProgramContext): string[] {
  const order = ['participation', 'prize_winner', 'winner']
  const prefix = (condition: string) => conditionPrefix[condition as keyof typeof conditionPrefix] ?? ''
  const capital = (line: string) => line.charAt(0).toUpperCase() + line.slice(1)
  const byCondition = (a: [string, unknown], b: [string, unknown]) => order.indexOf(a[0].split('|')[0]!) - order.indexOf(b[0].split('|')[0]!)

  const general = new Map<string, string[]>()
  const bound = new Map<string, { text: string; programs: string[] }>()
  for (const outcome of opportunity.outcomes) {
    const text = outcomeText(outcome)
    if (!text) continue
    const condition = outcome.condition ?? 'participation'
    if (outcome.program_id) {
      // The same benefit under the same terms for several programs is one line.
      const key = `${condition}|${text}${confirmText(outcome)}`
      const group = bound.get(key) ?? { text: `${text} {programs}${confirmText(outcome)}`, programs: [] }
      group.programs.push(outcome.program_id)
      bound.set(key, group)
    } else {
      general.set(condition, [...(general.get(condition) ?? []), text + confirmText(outcome)])
    }
  }
  const mineFirst = (group: { programs: string[] }) => (context?.mine && group.programs.some((id) => context.mine!.has(id)) ? 0 : 1)
  return [
    ...[...general].sort(byCondition).map(([condition, texts]) => capital(prefix(condition) + texts.join(', '))),
    ...[...bound]
      .sort((a, b) => mineFirst(a[1]) - mineFirst(b[1]) || byCondition(a, b))
      .map(([key, group]) => capital(prefix(key.split('|')[0]!) + group.text.replace('{programs}', programsText(group.programs, context)))),
  ]
}
