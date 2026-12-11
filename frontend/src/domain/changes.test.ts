import { describe, expect, it } from 'vitest'

import type { PlanChange } from '../api/types'
import { changeNote, outcomesSummary } from './changes'

const change = (patch: Partial<PlanChange>): PlanChange => ({
  event_id: 'e1',
  type: 'deadline_moved',
  origin: 'crawler',
  happened_at: '2026-12-11T05:00:00Z',
  summary: 'Сдвинулся срок: Курс по математике',
  outcome: 'proposed',
  plan_version_id: 'v2',
  version_number: 2,
  version_status: 'proposed',
  version_summary: null,
  source_url: null,
  ...patch,
})

describe('plan changes', () => {
  it('says what a change means for the person now', () => {
    expect(changeNote(change({}))).toMatch(/ждёт твоего решения/)
    expect(changeNote(change({ version_status: 'accepted' }))).toMatch(/принял/)
    expect(changeNote(change({ outcome: 'auto_applied' }))).toMatch(/подтверждать ничего не нужно/)
    expect(changeNote(change({ outcome: 'failed', plan_version_id: null }))).toMatch(/прежний маршрут/)
    expect(changeNote(change({ outcome: 'no_change' }))).toBeNull()
  })

  it('sums up for the staff what an event did to the plans', () => {
    expect(outcomesSummary([])).toMatch(/Ни один принятый маршрут/)
    expect(outcomesSummary(['proposed', 'proposed', 'failed'])).toBe('Затронуто 3 маршрута: предложен новый маршрут (2), перестроить не получилось (1).')
  })
})
