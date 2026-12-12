import { describe, expect, it } from 'vitest'

import type { Program } from '../api/types'
import { type Selection, moveProgram, passingScoreText, toggleProgram } from './goal'

function program(university: number, index: number, patch: Partial<Program> = {}): Program {
  return {
    id: `p-${university}-${index}`,
    organization_id: `org-${university}`,
    organization_name: `Вуз ${university}`,
    name: `Программа ${index}`,
    code: null,
    level: 'bachelor',
    is_active: true,
    tuition_price: null,
    max_total_score: 300,
    admission_stats: [],
    ...patch,
  }
}

function select(programs: Program[]): Selection {
  return programs.reduce<Selection>((selection, item) => {
    const result = toggleProgram(selection, item)
    if (!result.ok) throw new Error(result.reason)
    return result.selection
  }, [])
}

describe('toggleProgram', () => {
  it('allows 4 universities with 4 programs each', () => {
    const all = [1, 2, 3, 4].flatMap((university) => [1, 2, 3, 4].map((index) => program(university, index)))
    expect(select(all)).toHaveLength(16)
  })

  it('refuses a fifth program in one university', () => {
    const selection = select([1, 2, 3, 4].map((index) => program(1, index)))
    expect(toggleProgram(selection, program(1, 5))).toMatchObject({ ok: false })
  })

  it('refuses a fifth university but still lets add a program to a chosen one', () => {
    const selection = select([1, 2, 3, 4].map((university) => program(university, 1)))
    expect(toggleProgram(selection, program(5, 1))).toMatchObject({ ok: false })
    expect(toggleProgram(selection, program(4, 2))).toMatchObject({ ok: true })
  })

  it('removes a program that is already chosen', () => {
    const selection = select([program(1, 1), program(1, 2)])
    const result = toggleProgram(selection, program(1, 1))
    expect(result.ok && result.selection.map((item) => item.id)).toEqual(['p-1-2'])
  })
})

describe('moveProgram', () => {
  it('changes the order of preference and ignores moves past the ends', () => {
    const selection = select([program(1, 1), program(1, 2), program(2, 1)])
    expect(moveProgram(selection, 2, -1).map((item) => item.id)).toEqual(['p-1-1', 'p-2-1', 'p-1-2'])
    expect(moveProgram(selection, 0, -1)).toBe(selection)
    expect(moveProgram(selection, 2, 1)).toBe(selection)
  })
})

describe('passingScoreText', () => {
  it('always names the year and the scale, taking the latest known year', () => {
    const item = program(1, 1, {
      max_total_score: 400,
      admission_stats: [
        { year: 2025, funding: 'budget', passing_score: 360, places: null },
        { year: 2026, funding: 'budget', passing_score: 372, places: null },
        { year: 2026, funding: 'paid', passing_score: 310, places: null },
      ],
    })
    expect(passingScoreText(item, 'budget')).toBe('Проходной балл на бюджет в 2026 году: 372 из 400')
    expect(passingScoreText(item, 'paid')).toBe('Проходной балл на платное в 2026 году: 310 из 400')
  })

  it('says "unknown" instead of zero when there is no confirmed number', () => {
    const item = program(1, 1, { admission_stats: [{ year: 2026, funding: 'budget', passing_score: null, places: null }] })
    expect(passingScoreText(item, 'budget')).toBe('Проходной балл на бюджет неизвестен')
    expect(passingScoreText(item, 'paid')).toBe('Проходной балл на платное неизвестен')
  })
})
