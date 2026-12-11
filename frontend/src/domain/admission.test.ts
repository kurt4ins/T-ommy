import { describe, expect, it } from 'vitest'

import type { AdmissionResult, FundingComparison } from '../api/types'
import { gapChangeText, gapView, passingText, problemTexts, requiredSubjects, rulesNote, scoreKey, shiftableSubjects, shownComparisons, splitScoreKey } from './admission'

function comparison(patch: Partial<FundingComparison> = {}): FundingComparison {
  return { funding: 'budget', verdict: 'fails', passing_score: 297, passing_year: 2026, gap: -55, reasons: ['below_passing'], ...patch }
}

function result(patch: Partial<AdmissionResult> = {}): AdmissionResult {
  return {
    program_id: 'p1',
    total: 242,
    max_total_score: 300,
    rules_year: 2026,
    admission_year: 2028,
    rules_confirmed: false,
    subjects: [
      { subject: 'math', exam_kind: 'ege', choice_group: null, score: 82, basis: 'trial', min_score: 75, passes_minimum: true },
      { subject: 'informatics', exam_kind: 'ege', choice_group: null, score: null, basis: null, min_score: 75, passes_minimum: null },
      { subject: 'math', exam_kind: 'internal', choice_group: null, score: 60, basis: 'final', min_score: null, passes_minimum: null },
    ],
    extra_points: 0,
    without_exams: false,
    problems: [],
    benefits: [],
    comparisons: [comparison(), comparison({ funding: 'paid', verdict: 'passes', passing_score: 221, gap: 21, reasons: [] })],
    ...patch,
  }
}

describe('passingText', () => {
  it('never shows a passing score without its year', () => {
    expect(passingText(comparison())).toBe('Проходной балл на бюджет в 2026 году: 297')
    expect(passingText(comparison({ funding: 'paid', passing_score: 221 }))).toBe('Проходной балл на платное в 2026 году: 221')
  })

  it('says "unknown" instead of a number that is not there', () => {
    expect(passingText(comparison({ passing_score: null, passing_year: null }))).toBe('Проходной балл на бюджет неизвестен')
  })
})

describe('gapView', () => {
  it('states the difference in points and never a chance', () => {
    expect(gapView(comparison())).toEqual({ text: 'До проходного не хватает 55 баллов', tone: 'warning', reasons: [] })
    expect(gapView(comparison({ verdict: 'passes', gap: 21, reasons: [] }))).toEqual({ text: 'Твоя сумма выше проходного на 21 балл', tone: 'success', reasons: [] })
    expect(gapView(comparison({ verdict: 'passes', gap: 0, reasons: [] })).text).toBe('Твоя сумма равна проходному баллу')
  })

  it('shows no gap when there is nothing to compare', () => {
    expect(gapView(comparison({ verdict: 'unknown', gap: null, passing_score: null, reasons: ['passing_score_unknown'] }))).toEqual({
      text: null,
      tone: 'neutral',
      reasons: [],
    })
  })

  it('does not call a total above the passing score a success while a subject minimum is not passed', () => {
    const view = gapView(comparison({ verdict: 'fails', gap: 1, reasons: ['below_minimum'] }))
    expect(view.tone).toBe('warning')
    expect(view.reasons).toHaveLength(1)
  })

  it('names admission without exams', () => {
    expect(gapView(comparison({ verdict: 'without_exams', gap: null, reasons: [] })).text).toBe('Поступление без экзаменов по диплому олимпиады')
  })
})

describe('problemTexts', () => {
  it('keeps "minimum not passed" and "score missing" apart and names the subjects', () => {
    const texts = problemTexts(
      result({
        problems: [
          { reason: 'missing_score', subjects: ['informatics'] },
          { reason: 'below_minimum', subjects: ['math'] },
          { reason: 'missing_score', subjects: ['physics', 'informatics'], choice_group: 1 },
        ],
      }),
    )
    expect(texts).toEqual([
      'Не хватает балла по нужному предмету: информатика',
      'Не пройден минимум по предмету: математика',
      'Не хватает балла по нужному предмету: физика или информатика',
    ])
  })
})

describe('shownComparisons', () => {
  it('shows the paid gap only to a person who considers paid tuition', () => {
    expect(shownComparisons(result(), false).map((item) => item.funding)).toEqual(['budget'])
    expect(shownComparisons(result(), true).map((item) => item.funding)).toEqual(['budget', 'paid'])
  })
})

describe('rulesNote', () => {
  it('says which year the rules are from when the year of admission is not confirmed', () => {
    expect(rulesNote(result())).toBe('Условия 2028 года пока не подтверждены. Расчёт по правилам 2026 года')
    expect(rulesNote(result({ rules_confirmed: true }))).toBeNull()
  })
})

describe('gapChangeText', () => {
  it('describes how a scenario moves the gap', () => {
    expect(gapChangeText(comparison(), comparison({ gap: -45 }))).toBe('Было: не хватает 55 баллов. Станет: не хватает 45 баллов (+10)')
    expect(gapChangeText(comparison({ gap: -5 }), comparison({ gap: 5 }))).toBe('Было: не хватает 5 баллов. Станет: запас 5 баллов (+10)')
  })

  it('gives nothing when a side cannot be counted', () => {
    expect(gapChangeText(comparison({ gap: null }), comparison())).toBeNull()
  })
})

describe('subjects of the count', () => {
  it("keeps the university's own exam apart from the EGE of the same subject", () => {
    expect(scoreKey({ subject: 'math', exam_kind: 'internal' })).toBe('internal:math')
    expect(splitScoreKey('internal:math')).toEqual({ subject: 'math', exam_kind: 'internal' })
    expect(splitScoreKey('math')).toEqual({ subject: 'math', exam_kind: 'ege' })
  })

  it('offers for a scenario only the subjects the person has their own score for', () => {
    expect(shiftableSubjects([result()])).toEqual(['math', 'internal:math'])
    const replaced = result({ subjects: [{ subject: 'math', exam_kind: 'ege', choice_group: null, score: 100, basis: 'benefit', min_score: 75, passes_minimum: true }] })
    expect(shiftableSubjects([replaced])).toEqual([])
  })

  it('lists the subjects the programs ask for, those without a score first', () => {
    expect(requiredSubjects([result()])).toEqual(['informatics', 'math', 'internal:math'])
  })
})
