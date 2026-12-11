import { describe, expect, it } from 'vitest'

import { failedChecks } from './quarantine'

describe('failedChecks', () => {
  it('lists only the checks an extraction failed, with what went wrong', () => {
    const checks = {
      grounding: { passed: false, problems: ['Значение «96 часов» не найдено в тексте страницы'] },
      agreement: { passed: true, problems: [] },
      sanity: { passed: false, problems: [] },
      provenance: { passed: true, problems: [] },
      passed: false,
      dropped: [],
      review: { decision: 'accepted' },
    }
    expect(failedChecks(checks)).toEqual([
      { name: 'Значения не найдены в тексте страницы', problems: ['Значение «96 часов» не найдено в тексте страницы'] },
      { name: 'Не прошли правила здравого смысла', problems: [] },
    ])
  })

  it('survives a record with no stored checks', () => {
    expect(failedChecks({})).toEqual([])
  })
})
