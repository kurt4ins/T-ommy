import { describe, expect, it } from 'vitest'

import type { Opportunity } from '../api/types'
import { availableIntents, daysUntil, goalIntent, hoursOption, hoursRangeLabel, nearestDeadlines, parseStudy, regionValid, spoStage, studyLabel, studyValue, summarizePrograms } from './onboarding'

const opportunity = (id: string, deadline_on: string | null, extra: Partial<Opportunity> = {}) => ({ id, title: id, deadline_on, is_stale: false, ...extra }) as Opportunity

describe('onboarding answers', () => {
  it('reads the class or college year picked with one tap and rejects what the form never offers', () => {
    expect(parseStudy('school-10')).toEqual({ track: 'school', grade: 10 })
    expect(parseStudy('spo-3')).toEqual({ track: 'spo', grade: 3 })
    expect(parseStudy('school-5')).toBeNull()
    expect(parseStudy('spo-9')).toBeNull()
    expect(parseStudy('university-1')).toBeNull()
    expect(studyValue({ track: 'spo', grade: 2 })).toBe('spo-2')
  })

  it('names the study the way people say it', () => {
    expect(studyLabel({ track: 'school', grade: 11 })).toBe('11 класс')
    expect(studyLabel({ track: 'spo', grade: 1 })).toBe('Колледж, не выпускной курс')
    expect(studyLabel({ track: 'spo', grade: 4 })).toBe('Выпускной курс колледжа')
    expect(studyLabel({ track: 'spo', grade: 5 })).toBe('Колледж окончен')
    expect(spoStage(3)).toBe('studying')
  })

  it('offers a college only after the 9th grade, a university after the 11th grade or a college, an internship from the 10th grade', () => {
    expect(availableIntents({ track: 'school', grade: 8 })).toEqual(['college', 'university'])
    expect(availableIntents({ track: 'school', grade: 9 })).toEqual(['college', 'university'])
    expect(availableIntents({ track: 'school', grade: 10 })).toEqual(['university', 'internship'])
    expect(availableIntents({ track: 'school', grade: 11 })).toEqual(['university', 'internship'])
    expect(availableIntents({ track: 'spo', grade: 2 })).toEqual(['university', 'internship'])
    expect(availableIntents({ track: 'spo', grade: 5 })).toEqual(['university', 'internship'])
    expect(goalIntent('school')).toBe('university')
    expect(goalIntent('spo')).toBe('internship')
  })

  it('puts stored hours into the range that holds them', () => {
    expect(hoursOption(1)).toBe('2')
    expect(hoursOption(6)).toBe('5')
    expect(hoursOption(7)).toBe('8')
    expect(hoursOption(15)).toBe('12')
    expect(hoursOption(40)).toBe('16')
    expect(hoursOption(0)).toBeNull()
    expect(hoursRangeLabel(8)).toBe('7–10 часов')
  })

  it('needs a region of at least two letters', () => {
    expect(regionValid(' М ')).toBe(false)
    expect(regionValid('Москва')).toBe(true)
  })
})

describe('preview', () => {
  it('shows the soonest deadlines that have not passed and have been checked recently', () => {
    const items = [
      opportunity('later', '2027-03-01'),
      opportunity('passed', '2026-12-10'),
      opportunity('today', '2026-12-11'),
      opportunity('unknown', null),
      opportunity('stale', '2026-12-12', { is_stale: true }),
      opportunity('soon', '2026-12-15'),
    ]
    expect(nearestDeadlines(items, '2026-12-11', 3).map((item) => item.id)).toEqual(['today', 'soon', 'later'])
  })

  it('counts days to a deadline by calendar days', () => {
    expect(daysUntil('2026-12-11', '2026-12-11')).toBe(0)
    expect(daysUntil('2027-01-01', '2026-12-11')).toBe(21)
  })

  it('samples one program per university and counts only active programs', () => {
    const program = (id: string, organization_id: string, is_active = true) => ({ id, name: id, organization_id, organization_name: organization_id, is_active })
    const summary = summarizePrograms([program('a1', 'a'), program('a2', 'a'), program('b1', 'b'), program('c1', 'c', false), program('d1', 'd')], 2)
    expect(summary.sample.map((item) => item.id)).toEqual(['a1', 'b1'])
    expect(summary).toMatchObject({ programs: 4, universities: 3 })
  })
})
