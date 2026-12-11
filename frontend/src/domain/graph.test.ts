import { describe, expect, it } from 'vitest'

import { step, variants, version } from '../test/fixtures'
import { buildRouteModel, orderForList, progressOf, servesText, sharedShare } from './graph'
import { layoutRoute } from './layout'

describe('buildRouteModel', () => {
  it('marks a step that serves several variants as shared and lists them by preference', () => {
    const model = buildRouteModel(version({ steps: [step('a', { serves_variant_ids: ['v2', 'v1'] }), step('b')] }), variants)
    expect(model.nodes.map((node) => [node.id, node.shared])).toEqual([
      ['a', true],
      ['b', false],
    ])
    expect(model.nodes[0]!.serves).toEqual(['ВШЭ · ПМИ', 'ИТМО · ПИ'])
  })

  it('draws a shared step once even when the server repeats it', () => {
    const model = buildRouteModel(version({ steps: [step('a'), step('a'), step('b')] }), variants)
    expect(model.nodes.map((node) => node.id)).toEqual(['a', 'b'])
  })

  it('ignores variants it does not know and does not count them towards sharing', () => {
    const model = buildRouteModel(version({ steps: [step('a', { serves_variant_ids: ['v1', 'gone', 'v1'] })] }), variants)
    expect(model.nodes[0]).toMatchObject({ shared: false, serves: ['ВШЭ · ПМИ'] })
  })

  it('drops edges it cannot draw: to a missing step, to itself, repeated', () => {
    const model = buildRouteModel(
      version({
        steps: [step('a'), step('b')],
        edges: [
          { from_step_id: 'a', to_step_id: 'b', reason: 'requirement' },
          { from_step_id: 'a', to_step_id: 'b', reason: 'next_stage' },
          { from_step_id: 'a', to_step_id: 'a', reason: 'requirement' },
          { from_step_id: 'a', to_step_id: 'zzz', reason: 'requirement' },
        ],
      }),
      variants,
    )
    expect(model.edges).toEqual([{ from_step_id: 'a', to_step_id: 'b', reason: 'requirement' }])
  })
})

describe('orderForList', () => {
  const order = (v: ReturnType<typeof version>) => orderForList(buildRouteModel(v, variants)).map((node) => node.id)

  it('never puts a step before the step it depends on, even when its week is earlier', () => {
    const v = version({
      steps: [step('late', { week_start: '2027-01-04' }), step('first', { week_start: '2027-03-01' })],
      edges: [{ from_step_id: 'first', to_step_id: 'late', reason: 'requirement' }],
    })
    expect(order(v)).toEqual(['first', 'late'])
  })

  it('orders independent steps by week, then by priority', () => {
    const v = version({
      steps: [
        step('c', { week_start: '2027-02-01' }),
        step('low', { week_start: '2027-01-04', priority: 1 }),
        step('high', { week_start: '2027-01-04', priority: 3 }),
      ],
    })
    expect(order(v)).toEqual(['high', 'low', 'c'])
  })

  it('still shows every step when the edges form a cycle', () => {
    const v = version({
      steps: [step('a'), step('b'), step('c')],
      edges: [
        { from_step_id: 'a', to_step_id: 'b', reason: 'requirement' },
        { from_step_id: 'b', to_step_id: 'a', reason: 'requirement' },
      ],
    })
    expect(order(v).sort()).toEqual(['a', 'b', 'c'])
  })
})

describe('sharing and progress', () => {
  it('counts the share of shared steps', () => {
    expect(sharedShare([{ shared: true }, { shared: false }, { shared: false }, { shared: true }])).toBe(0.5)
    expect(sharedShare([])).toBe(0)
  })

  it('describes whom a step serves', () => {
    expect(servesText([])).toBeNull()
    expect(servesText(['ВШЭ · ПМИ'])).toBe('Для варианта: ВШЭ · ПМИ')
    expect(servesText(['ВШЭ · ПМИ', 'ИТМО · ПИ', 'ИТМО · ИВТ'])).toBe('Общий шаг для 3 вариантов: ВШЭ, ИТМО')
  })

  it('leaves steps that are no longer needed out of the progress', () => {
    expect(progressOf([{ status: 'done' }, { status: 'planned' }, { status: 'not_needed' }, { status: 'failed' }])).toEqual({ done: 1, total: 3 })
  })
})

describe('layoutRoute', () => {
  it('places every step and puts a step to the right of the step it depends on', async () => {
    const model = buildRouteModel(
      version({ steps: [step('a'), step('b'), step('c')], edges: [{ from_step_id: 'a', to_step_id: 'b', reason: 'requirement' }] }),
      variants,
    )
    const positions = await layoutRoute(model)
    expect(Object.keys(positions).sort()).toEqual(['a', 'b', 'c'])
    expect(positions.b!.x).toBeGreaterThan(positions.a!.x)
  })
})
