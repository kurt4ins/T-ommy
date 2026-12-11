import { describe, expect, it } from 'vitest'

import type { Outcome } from '../api/types'
import { outcomeLines } from './opportunity'

function outcome(type: Outcome['type'], patch: Partial<Outcome> = {}): Outcome {
  return { id: `${type}-${patch.subject ?? ''}`, type, condition: 'participation', confirm_min_score: null, skill_code: null, level: null, program_id: null, subject: null, points: null, next_opportunity_id: null, ...patch }
}

describe('outcomeLines', () => {
  it('says who gets what: for taking part first, then for prize winners', () => {
    const lines = outcomeLines({
      outcomes: [
        outcome('admission_without_exams', { condition: 'prize_winner' }),
        outcome('skill', { skill_code: 'olymp_informatics', level: 2 }),
        outcome('exam_100', { condition: 'prize_winner', subject: 'informatics' }),
      ],
    })
    expect(lines).toEqual([
      'Навык «Олимпиадная информатика», средний уровень',
      'Призёрам и победителям: поступление без экзаменов, 100 баллов по предмету «информатика»',
    ])
  })

  it('does not present a benefit that needs a confirming score as unconditional', () => {
    const [line] = outcomeLines({ outcomes: [outcome('exam_100', { condition: 'winner', subject: 'math', confirm_min_score: 75 })] })
    expect(line).toBe('Победителям: 100 баллов по предмету «математика» (нужно подтвердить баллом ЕГЭ от 75)')
  })

  it('gives nothing for an opportunity without outcomes in the single format', () => {
    expect(outcomeLines({ outcomes: [] })).toEqual([])
    expect(outcomeLines({ outcomes: [outcome('skill')] })).toEqual([])
  })
})
