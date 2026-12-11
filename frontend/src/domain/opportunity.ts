import type { Opportunity, Outcome } from '../api/types'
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

/**
 * What an opportunity gives, in words, from the catalog's single format.
 * Outcomes with the same condition go into one line; the condition (who gets it) is said first.
 * A benefit that needs a confirming exam score says so: it is not unconditional.
 */
export function outcomeLines(opportunity: Pick<Opportunity, 'outcomes'>): string[] {
  const groups = new Map<string, string[]>()
  for (const outcome of opportunity.outcomes) {
    const text = outcomeText(outcome)
    if (!text) continue
    const confirm = outcome.confirm_min_score ? ` (нужно подтвердить баллом ЕГЭ от ${outcome.confirm_min_score})` : ''
    const key = outcome.condition ?? 'participation'
    groups.set(key, [...(groups.get(key) ?? []), text + confirm])
  }
  const order = ['participation', 'prize_winner', 'winner']
  return [...groups]
    .sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0]))
    .map(([condition, texts]) => {
      const line = conditionPrefix[condition as keyof typeof conditionPrefix] + texts.join(', ')
      return line.charAt(0).toUpperCase() + line.slice(1)
    })
}
