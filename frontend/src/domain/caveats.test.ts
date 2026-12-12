import { describe, expect, it } from 'vitest'

import type { PlanMetrics } from '../api/types'
import { benefitGaps, overloadView, pendingFacts, skillGaps, targetNotes } from './caveats'

const metrics = (patch: Partial<PlanMetrics>): PlanMetrics => ({ hours_per_week: 6, money: 0, ...patch })

describe('plan caveats', () => {
  it('names the skills the catalog cannot give, once each, and ignores other gaps', () => {
    const uncovered = [
      { kind: 'skill' as const, variant_id: 'v1', subject: 'python', level: 2 },
      { kind: 'skill' as const, variant_id: 'v2', subject: 'python', level: 2 },
      { kind: 'benefit' as const, variant_id: 'v1', subject: null, level: null },
    ]
    expect(skillGaps(metrics({ uncovered }))).toHaveLength(1)
    expect(skillGaps(metrics({ uncovered }))[0]).toMatch(/средний уровень/)
    expect(skillGaps(metrics({}))).toEqual([])
    expect(skillGaps(null)).toEqual([])
  })

  it('passes on why the olympiads do not cover every program, without empty lines', () => {
    expect(benefitGaps(metrics({ benefit_gaps: ['Для «ПИ» в каталоге нет олимпиад с льготами при поступлении', ' '] }))).toEqual([
      'Для «ПИ» в каталоге нет олимпиад с льготами при поступлении',
    ])
    expect(benefitGaps(metrics({}))).toEqual([])
    expect(benefitGaps(null)).toEqual([])
  })

  it('offers the three ways out of an overloaded plan with the hours that would be enough', () => {
    const view = overloadView(metrics({ overload: { capacity: 4, dropped: ['Курс по алгоритмам'], enough_hours_per_week: 7, options: ['remove_variant', 'replace_step', 'add_hours'] } }))
    expect(view?.dropped).toEqual(['Курс по алгоритмам'])
    expect(view?.exits.map((exit) => exit.kind)).toEqual(['add_hours', 'replace_step', 'remove_variant'])
    expect(view?.exits[0]?.text).toBe('Добавить часы: хватит 7 в неделю')
  })

  it('does not promise hours when no number of hours helps, and says nothing when the plan fits', () => {
    const view = overloadView(metrics({ overload: { capacity: 4, dropped: [], enough_hours_per_week: null, options: ['add_hours'] } }))
    expect(view?.exits).toEqual([{ kind: 'add_hours', text: 'Добавить часы в неделю' }])
    expect(overloadView(metrics({}))).toBeNull()
  })

  it('shows where else to apply apart from the facts that wait for confirmation', () => {
    const value = metrics({
      unconfirmed_facts: ['Стажировка в Яндексе: Отклик не прошёл. Ещё можно откликнуться: Стажировка в Т-Банке', 'Курс: Срок неизвестен'],
      unconfirmed_fact_details: [
        { kind: 'target', ref_id: 'o1', title: 'Стажировка в Яндексе', detail: 'Отклик не прошёл. Ещё можно откликнуться: Стажировка в Т-Банке' },
        { kind: 'deadline', ref_id: 'o2', title: 'Курс', detail: 'Срок неизвестен' },
      ],
    })
    expect(targetNotes(value)).toEqual(['Отклик не прошёл. Ещё можно откликнуться: Стажировка в Т-Банке'])
    expect(pendingFacts(value)).toEqual(['Курс: Срок неизвестен'])
    expect(pendingFacts(metrics({ unconfirmed_facts: ['Факт'] }))).toEqual(['Факт'])
  })
})
