import { describe, expect, it } from 'vitest'

import { ALL_REGIONS, knownRegion, searchRegions } from './regions'

describe('regions', () => {
  it('lists every region of the country once', () => {
    expect(ALL_REGIONS).toHaveLength(89)
    expect(new Set(ALL_REGIONS).size).toBe(89)
  })

  it('offers every region in alphabetical order before anything is typed', () => {
    const all = searchRegions('  ').map((match) => match.region)
    expect(all).toHaveLength(89)
    expect(all.slice(0, 2)).toEqual(['Алтайский край', 'Амурская область'])
  })

  it('finds a region by the start of its name or of any word in it', () => {
    expect(searchRegions('сверд').map((match) => match.region)).toEqual(['Свердловская область'])
    expect(searchRegions('Татар')[0]).toEqual({ region: 'Республика Татарстан', via: null })
    expect(searchRegions('северная ос').map((match) => match.region)).toEqual(['Республика Северная Осетия — Алания'])
    expect(searchRegions('ЯМАЛ').map((match) => match.region)).toEqual(['Ямало-Ненецкий автономный округ'])
  })

  it('finds a region by a city in it and says which city led there', () => {
    expect(searchRegions('екатерин')).toEqual([{ region: 'Свердловская область', via: 'Екатеринбург' }])
    expect(searchRegions('питер')).toEqual([{ region: 'Санкт-Петербург', via: 'Питер' }])
  })

  it('names the region first when both the name and a city match', () => {
    expect(searchRegions('новосиб')).toEqual([{ region: 'Новосибирская область', via: null }])
  })

  it('finds nothing for words that are no region', () => {
    expect(searchRegions('атлантида')).toEqual([])
  })

  it('reads an old answer typed by hand as the region of the list', () => {
    expect(knownRegion('  свердловская  ОБЛАСТЬ ')).toBe('Свердловская область')
    expect(knownRegion('Урал')).toBeNull()
  })
})
