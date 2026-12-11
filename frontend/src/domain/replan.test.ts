import { describe, expect, it } from 'vitest'

import { viewReplan } from './replan'

describe('viewReplan', () => {
  const view = viewReplan({
    reason: 'Сдвинулся срок',
    source_url: null,
    changed: [
      { step_id: 'new', title: 'Новый', kind: 'added', before: null, after: '6 часов' },
      { step_id: 'moved', title: 'Олимпиада', kind: 'moved', before: '2027-01-15', after: '2027-01-01' },
      { step_id: 'gone', title: 'Курс', kind: 'removed', before: null, after: null },
    ],
    kept: [
      { step_id: 'a', title: 'Сделанный', status: 'done' },
      { step_id: 'b', title: 'В работе', status: 'in_progress' },
      { step_id: 'c', title: 'Впереди', status: 'planned' },
    ],
  })

  it('separates finished steps from the steps that simply do not change', () => {
    expect(view.keptDone).toEqual([{ step_id: 'a', title: 'Сделанный' }])
    expect(view.keptOpen.map((item) => item.step_id)).toEqual(['b', 'c'])
  })

  it('shows losses before additions and dates as dates', () => {
    expect(view.changed.map((item) => item.kind)).toEqual(['removed', 'moved', 'added'])
    expect(view.changed[1]).toMatchObject({ beforeText: '15 января 2027', afterText: '1 января 2027' })
    expect(view.changed[2]).toMatchObject({ beforeText: null, afterText: '6 часов' })
  })
})
