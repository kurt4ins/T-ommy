import { describe, expect, it } from 'vitest'

import { step, variants, version } from '../test/fixtures'
import { compareStrategies, summarizeStrategy } from './comparison'

const today = '2027-01-10'

describe('summarizeStrategy', () => {
  it('shows up to three deadlines that are still ahead, the nearest first, without finished steps', () => {
    const v = version({
      steps: [
        step('past', { deadline_on: '2027-01-01' }),
        step('d', { deadline_on: '2027-05-01' }),
        step('b', { deadline_on: '2027-02-01' }),
        step('done', { deadline_on: '2027-01-15', status: 'done' }),
        step('a', { deadline_on: '2027-01-10' }),
        step('c', { deadline_on: '2027-03-01' }),
        step('none'),
      ],
    })
    expect(summarizeStrategy(v, variants, 10, today).nearestDeadlines.map((item) => item.step_id)).toEqual(['a', 'b', 'c'])
  })

  it('counts the share of shared steps from the steps when the server sent none', () => {
    const v = version({ steps: [step('a', { serves_variant_ids: ['v1', 'v2'] }), step('b'), step('c'), step('d')] })
    expect(summarizeStrategy(v, variants, 10, today)).toMatchObject({ sharedShare: 0.25, sharedSteps: 1, totalSteps: 4 })
  })

  it("prefers the server's share of shared steps", () => {
    const v = version({ steps: [step('a')], metrics: { hours_per_week: 5, money: 0, shared_step_share: 0.4 } })
    expect(summarizeStrategy(v, variants, 10, today).sharedShare).toBe(0.4)
  })

  it('reports how many hours a week the plan is over what the person has', () => {
    const v = version({ metrics: { hours_per_week: 11, money: 0 } })
    expect(summarizeStrategy(v, variants, 8, today).overloadHours).toBe(3)
    expect(summarizeStrategy(v, variants, 12, today).overloadHours).toBe(0)
    expect(summarizeStrategy(v, variants, null, today).overloadHours).toBe(0)
  })

  it('keeps unknown values unknown instead of turning them into zero', () => {
    const summary = summarizeStrategy(version({ metrics: null }), variants, 8, today)
    expect(summary).toMatchObject({ hoursPerWeek: null, money: null, risk: null, overloadHours: 0 })
  })

  it('is conditional when the version says so or lists unconfirmed facts', () => {
    expect(summarizeStrategy(version({ feasibility: 'conditional' }), variants, 8, today).conditional).toBe(true)
    const withFacts = version({ metrics: { hours_per_week: 5, money: 0, unconfirmed_facts: ['Льгота не подтверждена'] } })
    expect(summarizeStrategy(withFacts, variants, 8, today)).toMatchObject({ conditional: true, unconfirmedFacts: ['Льгота не подтверждена'] })
    expect(summarizeStrategy(version(), variants, 8, today).conditional).toBe(false)
  })
})

describe('compareStrategies', () => {
  const a = version({ id: 'a', number: 2, metrics: { hours_per_week: 9, money: 4900 }, steps: [step('s1', { serves_variant_ids: ['v1', 'v2'] }), step('s2')] })
  const b = version({ id: 'b', number: 1, metrics: { hours_per_week: 5, money: 0 }, steps: [step('s1', { serves_variant_ids: ['v1', 'v2'] })] })
  const c = version({ id: 'c', number: 3, metrics: { hours_per_week: 5, money: 4900 }, steps: [step('s3')] })

  it('keeps the order of version numbers', () => {
    expect(compareStrategies([a, b, c], variants, 8, today).strategies.map((item) => item.version.id)).toEqual(['b', 'a', 'c'])
  })

  it('points out the lightest, the cheapest and the one with most shared steps, ties included', () => {
    const comparison = compareStrategies([a, b, c], variants, 8, today)
    expect(comparison.leastHours).toEqual(['b', 'c'])
    expect(comparison.leastMoney).toEqual(['b'])
    expect(comparison.mostShared).toEqual(['b'])
  })

  it('points out nothing when all strategies are equal or there is a single one', () => {
    expect(compareStrategies([a, { ...a, id: 'a2', number: 5 }], variants, 8, today)).toMatchObject({ leastHours: [], leastMoney: [], mostShared: [] })
    expect(compareStrategies([a], variants, 8, today)).toMatchObject({ leastHours: [], leastMoney: [], mostShared: [] })
  })

  it('counts shared steps as worth showing only when the goal has several variants', () => {
    expect(compareStrategies([a, b], variants, 8, today).sharedMatters).toBe(true)
    expect(compareStrategies([a, b], variants.slice(0, 1), 8, today).sharedMatters).toBe(false)
  })

  it('does not let a strategy with unknown numbers win', () => {
    const unknown = version({ id: 'u', number: 4, metrics: null, steps: [step('s4')] })
    const comparison = compareStrategies([a, b, unknown], variants, 8, today)
    expect(comparison.leastHours).toEqual(['b'])
    expect(comparison.leastMoney).toEqual(['b'])
  })
})
