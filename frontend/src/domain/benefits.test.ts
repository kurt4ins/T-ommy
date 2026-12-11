import { describe, expect, it } from 'vitest'

import { benefitLines } from './benefits'

const benefit = (extra: Record<string, unknown>) => ({ type: 'admission_without_exams', subject: null, points: null, program_id: null, confirm_min_score: null, ...extra })

describe('what an achievement gives', () => {
  it('folds the same benefit at several programs into one line with the lowest confirming score', () => {
    const lines = benefitLines({
      benefits: [
        benefit({ program_id: 'a', confirm_min_score: 80 }),
        benefit({ program_id: 'b', confirm_min_score: 75 }),
        benefit({ program_id: 'c', confirm_min_score: 85 }),
        benefit({ type: 'exam_100', subject: 'math', program_id: 'd', confirm_min_score: 75 }),
      ],
    })
    expect(lines).toEqual(['Без экзаменов, ЕГЭ от 75 · 3 программы', '100 баллов: математика, ЕГЭ от 75'])
  })

  it('drops the score when any program gives the benefit without one', () => {
    expect(benefitLines({ benefits: [benefit({ program_id: 'a', confirm_min_score: 80 }), benefit({ program_id: 'b' })] })).toEqual(['Без экзаменов · 2 программы'])
  })
})
