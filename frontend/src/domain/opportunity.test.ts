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

  it('names the programs a benefit works for, the confirming exam and its score', () => {
    const outcomes = [
      outcome('exam_100', { condition: 'prize_winner', subject: 'informatics' }),
      outcome('admission_without_exams', { id: 'a', condition: 'prize_winner', program_id: 'p1', subject: 'informatics', confirm_min_score: 75 }),
      outcome('admission_without_exams', { id: 'b', condition: 'prize_winner', program_id: 'p2', subject: 'informatics', confirm_min_score: 75 }),
      outcome('admission_without_exams', { id: 'c', condition: 'winner', program_id: 'p3', subject: 'informatics', confirm_min_score: 90 }),
    ]
    const names = new Map([['p1', 'Программная инженерия'], ['p2', 'Прикладная математика'], ['p3', 'Компьютерные науки']])
    expect(outcomeLines({ outcomes }, { names })).toEqual([
      'Призёрам и победителям: 100 баллов по предмету «информатика»',
      'Призёрам и победителям: поступление без экзаменов на программы «Программная инженерия», «Прикладная математика» (нужно подтвердить баллом ЕГЭ по предмету «информатика» от 75)',
      'Победителям: поступление без экзаменов на программу «Компьютерные науки» (нужно подтвердить баллом ЕГЭ по предмету «информатика» от 90)',
    ])
  })

  it("puts the benefits for the person's own programs first and only counts the others", () => {
    const outcomes = [
      outcome('admission_without_exams', { id: 'a', condition: 'prize_winner', program_id: 'p1', subject: 'math', confirm_min_score: 75 }),
      outcome('admission_without_exams', { id: 'b', condition: 'prize_winner', program_id: 'p2', subject: 'math', confirm_min_score: 75 }),
      outcome('admission_without_exams', { id: 'c', condition: 'winner', program_id: 'p3', subject: 'math', confirm_min_score: 85 }),
    ]
    const names = new Map([['p1', 'А'], ['p2', 'Б'], ['p3', 'В']])
    const lines = outcomeLines({ outcomes }, { names, mine: new Set(['p3']) })
    expect(lines[0]).toBe('Победителям: поступление без экзаменов на программу «В» (нужно подтвердить баллом ЕГЭ по предмету «математика» от 85)')
    expect(lines[1]).toBe('Призёрам и победителям: поступление без экзаменов на 2 программы (нужно подтвердить баллом ЕГЭ по предмету «математика» от 75)')
    expect(outcomeLines({ outcomes })[0]).toMatch(/на 2 программы/)
  })
})
